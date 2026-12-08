# Uploaded traffic workspace

Open the local dashboard, choose a CSV or Parquet file, inspect its schema and preview, and save its feature contract. Run either eligible model or both. Reopen a dataset from Datasets and select its stored analysis. The two charts show the current page of forecast issue times. The CICIDS2017 benchmark and Windows loopback capture have their own navigation entries and data sources.

## Components and persistence

| Component | Responsibility |
|---|---|
| UploadWorkspace.jsx | File selection and drag and drop, transfer progress, schema and label previews, explicit mapping, job polling, pagination and results |
| backend.py, upload_limits.py, upload_api.py | Local HTTP service, bounded intake, SQLite library and job lifecycle |
| upload_worker.py, upload_engine.py | Timed processing subprocess, streamed normalization, DuckDB inspection and ordering, batched inference and Parquet output |
| data/uploads/library.sqlite3 | Dataset identities, metadata, mapping and immutable analysis configuration |
| data/uploads/<dataset ID>/ | Original source bytes and normalized table.parquet with one-based source record numbers |
| data/uploads/<dataset ID>/<analysis ID>/ | Frozen contract.json and requested result tables. A staging directory is renamed before marking a job complete. |
| replay.py, live_capture.py | Separate historical and local capture services |
| model_manifest.json | SHA-256 inventory of original deployment artifacts |
| upload_experiment.py, upload_experiment_results.json | Independent feature experiment and measured validation/test metrics |

SQLite owns the original display name. Paths use server-generated identifiers. Only server-controlled model files are loaded. Dataset deletion removes its jobs, original, normalized table and results. Restart marks interrupted analyses failed and removes staging directories. Back up the upload root with the server stopped to preserve a consistent library. Run one backend worker per library. A second server must use a different FLOW_UPLOAD_ROOT. The service is for one trusted local user and provides no account isolation or encryption at rest.

## HTTP contract

The Vite proxy forwards /api to FastAPI. All paths below are relative to /api/datasets. Dataset and job identifiers are scoped and checked together.

| Method | Path | Purpose |
|---|---|---|
| POST | /?name=traffic.csv | Raw request body. Returns inspected metadata with HTTP 201 |
| GET | / | Library |
| GET | /{id} | Metadata, default or saved mapping, compatibility reasons, jobs |
| GET | /{id}/preview | Column names and up to 12 rows |
| PUT | /{id}/profile | Save versioned profile, mapping, units, time semantics and confirmations |
| GET | /{id}/compatibility | Reasons each model cannot run. Empty list means eligible under the declared contract |
| POST | /{id}/analyses | JSON modes array containing classification, forecasting, or both. Returns HTTP 202 and job ID |
| GET | /{id}/analyses/{job} | Running, complete or failed status, configuration snapshot, summary and error |
| GET | /{id}/analyses/{job}/flows | Source record number, predicted class, uncalibrated score and row error |
| GET | /{id}/analyses/{job}/forecasts | Session, issue and target UTC time, issue-minute flows, risk, threshold decision and retrospective coverage |
| GET | /{id}/analyses/{job}/analytics | Class counts, coverage, excluded records, invalid mapped fields and forecast diagnostics |
| DELETE | /{id} | Delete this dataset and its results |

Result tables accept offset from zero and limit from 1 through 250. Errors use 404 for unknown IDs or an unrequested model, 409 for active processing or unpublished results, 413 for oversized input, 415 for unsupported formats, 422 for invalid data/contracts and 507 for insufficient local storage. Older /api/uploads remains a small-file inspection endpoint used by the original integration test.

## Contracts and limitations

Directional flows v1 uses prepare.FEATURES order. The classifier needs duration, forward and backward packet counts, forward and backward payload-byte totals, first-packet SYN and ACK indicators, destination port and numeric IP protocol. Forward follows the initiating endpoint. Duration is microseconds, or milliseconds explicitly converted to microseconds. Durations must lie between zero and 10 billion microseconds. Other model inputs are nonnegative integers. Port is at most 65535, protocol at most 255 and each flag indicator at most one. Numeric strings are accepted. NaN, infinity, absent and invalid inputs exclude that row. Predictions retain source row numbers. Classification needs no clock. The score is the largest class vote probability. A novel attack can receive a known label, including BENIGN.

Completed minutes v1 consumes forecast.SIGNALS order. Each record must represent one fully observed minute per session. Counters sum completed flow quantities. Duration is the arithmetic mean. For timestamped individual flows the first seven flow features suffice for forecasting. Destination port and protocol are independent classifier requirements. The user confirms exporter semantics and coverage because these cannot be established from names alone. The UTC clock must be ISO year-month-day with hour and minute, optional seconds/fractions and optional Z. For raw flow completion timestamps, select exact feature availability and the worker rounds upward. Convert local timestamps and account for any export delay before upload. Supply session IDs whenever a file contains separate capture runs.

The independent inference loop sorts externally by session and completed-minute end and keeps ten consecutive valid minutes. It calls the original log1p, scaler, float32 and chronological prediction functions. Gaps, invalid aggregate bins, repeated aggregate bins and session changes break history. An unlocatable row disables forecasting for the file. Missing port/protocol can exclude a classification while leaving the minute forecast eligible. Labels and future bins are excluded from the feature matrix. A five-minute forecast targets the single minute ending at issue + 5, using the frozen 0.10 threshold. The retrospective observed flag requires continuous valid coverage through the target. It does not report whether an attack actually happened. Upload results have no measured accuracy without independently aligned ground truth.

Raw duplicates are counted after trimming and normalization, and retained. Identical rows can describe two genuine flows. Exporters must resolve accidental duplicated flow records before declaring coverage. CSV columns start as text. Scalar Parquet types are reported before normalization. Annotation frequency tables show the twenty most frequent values of recognised label columns. Field-mapping confirmation cannot establish transfer accuracy on a new network.

Limits include 64 MiB per file, two million records, 128 columns, 8192 characters per cell, 128 KiB per CSV physical line and a 256 MiB expanded Parquet metadata limit. UTF-8 CSV uses comma separation. Processing is serialized with a five-minute worker timeout. DuckDB uses one thread, a 384 MB working memory setting and up to 1 GB temporary storage. Intake requires 2 GiB free disk and checks the existing library against a 4 GiB threshold. These are application-level limits. A hard OS memory sandbox and authenticated multi-user deployment remain future work.

## Additional corpus review

| Corpus | Evidence and suitability |
|---|---|
| CSE-CIC-IDS2018 | Multiple attack scenarios, departments and per-machine logs broaden traffic diversity. CICFlowMeter-V3 features are promising. Per-host capture overlap, field definitions, timezone and release time need auditing before whole-network minute aggregation. [UNB](https://www.unb.ca/cic/datasets/ids-2018.html) |
| UNSW-NB15 | Nine attack families span substantially different categories. Argus and Bro features have different measurement definitions. Raw captures and event records offer a path to re-extraction. The published train/test partitions alone do not establish continuous minute coverage. [UNSW](https://research.unsw.edu.au/projects/unsw-nb15-dataset) |
| CIC-DDoS2019 | Timestamped CICFlowMeter-V3 flows and varied DDoS families support a focused shift study. Scheduled scenarios and a narrow attack mix limit inference about general onset forecasting. [UNB](https://www.unb.ca/cic/datasets/ddos-2019.html) |

This was a source and feature-contract review. No external corpus was pooled, and no external class frequencies, missing rates, continuity statistics or transfer scores were measured. An external evaluation needs a separate extractor audit, per-session coverage and imbalance report, locked temporal splits and an untouched test period. The existing Friday recording is already a known benchmark.


Saving a profile runs a full mapped-value preflight, reports invalid field counts, valid flow count, time coverage and the number of eligible continuous forecast windows. Upload inference verifies the deployment artifact hashes against model_contract.json before loading the models. Each new analysis summary records the contract digest. Reproducing the exact deployed predictions on another machine requires these verified files. A retrained deployment needs its own validation and versioned contract.

### Example minute profile

The following mapping pairs model fields with source headers. Set the confirmations to true only after verifying the measurements and capture coverage. One session per file is the default when Capture session is omitted.

```json
{
  "profile": "Completed minutes v1",
  "duration_unit": "us",
  "clock_mode": "minute_end",
  "confirmed": true,
  "coverage": true,
  "mapping": {
    "Completed minute": "minute",
    "Flows": "flow_count",
    "Forward packets": "forward_packets",
    "Return packets": "backward_packets",
    "Forward bytes": "forward_payload_bytes",
    "Return bytes": "backward_payload_bytes",
    "SYN flags": "first_packet_syn_total",
    "ACK flags": "first_packet_ack_total",
    "Mean duration": "mean_duration_us"
  }
}
```

After saving this profile with PUT, POST an analysis body of `{"modes":["forecasting"]}`. Poll the returned job ID until complete or failed. Fetch forecasts and analytics using the same dataset and job ID.

## Replay an uploaded dataset

Open **Live simulation**, select the uploaded dataset and a completed analysis, then press **Play**. Playback advances through recorded minutes in session and timestamp order. Pause, resume, reset and speed controls operate on the selected upload. A missing forecast displays a dash. **Attack forecasting** uses the same dataset selection and shows saved five-minute scores, issue and target times, and retrospective target coverage. For new uploads, use **Inspect dataset and run models** to confirm the mapping and choose **Run both**. Classification requires the flow profile. Minute aggregate uploads support forecasting and traffic volume playback.

GET /api/datasets/{id}/analyses/{job}/replay/minutes returns paginated recorded minutes joined to the selected analysis results. The browser plays those records locally. The historical benchmark replay and physical Live capture remain separate sources.
