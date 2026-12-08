"""Versioned, label-free contracts for user supplied tables."""

import csv
import hashlib
import json
from pathlib import Path
from collections import Counter, deque
from datetime import timedelta

import duckdb
import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from forecast import HORIZON, SIGNALS, WINDOW, predict, scale
from prepare import FEATURES
from replay import resources

BATCH = 4096
MAX_ROWS = 2_000_000
CLOCK = "Completed minute"
SESSION = "Capture session"
FLOW = "Directional flows v1"
MINUTE = "Completed minutes v1"


def connect(folder):
    return duckdb.connect(
        config={
            "memory_limit": "384MB",
            "threads": "1",
            "temp_directory": str(folder / "spill"),
            "max_temp_directory_size": "1GB",
        }
    )


def inspect_file(folder, suffix):
    src = folder / "source"
    out = folder / "table.parquet"
    if suffix == ".csv":
        handle = src.open(encoding="utf-8-sig", newline="")

        def bounded_lines():
            while line := handle.readline(131073):
                if len(line) > 131072:
                    raise ValueError("CSV line exceeds 128 KiB")
                yield line

        reader = csv.reader(bounded_lines(), strict=True)
        names = next(reader, [])
        types = ["CSV text"] * len(names)

        def batches():
            from itertools import islice

            while rows := list(islice(reader, 128)):
                if any(len(r) != len(names) for r in rows):
                    raise ValueError("Inconsistent CSV row width")
                yield rows
    else:
        handle = src.open("rb")
        pf = pq.ParquetFile(
            handle, thrift_string_size_limit=2**20, thrift_container_size_limit=100000
        )
        names = pf.schema_arrow.names
        types = [str(f.type) for f in pf.schema_arrow]
        if (
            pf.metadata.num_rows > MAX_ROWS
            or sum(
                pf.metadata.row_group(i).total_byte_size
                for i in range(pf.num_row_groups)
            )
            > 256 * 2**20
        ):
            raise ValueError("Expanded Parquet exceeds inspection limit")
        if any(
            pa.types.is_nested(f.type) or pa.types.is_binary(f.type)
            for f in pf.schema_arrow
        ):
            raise ValueError("Only flat scalar tables are supported")

        def batches():
            for b in pf.iter_batches(batch_size=BATCH):
                yield zip(*(a.to_pylist() for a in b.columns))

    try:
        names = [x.strip() for x in names]
        if (
            not 1 <= len(names) <= 128
            or len(set(names)) != len(names)
            or any(not x or len(x) > 256 or "\x00" in x for x in names)
        ):
            raise ValueError("Invalid, repeated or excessive column names")
        cols = [f"c{i}" for i in range(len(names))]
        schema = pa.schema(
            [("source_row", pa.int64()), *((c, pa.string()) for c in cols)]
        )
        count = 0
        missing = Counter()
        preview = []
        with pq.ParquetWriter(out, schema) as writer:
            for batch in batches():
                values = [[] for c in cols]
                ids = []
                for row in batch:
                    count += 1
                    if count > MAX_ROWS:
                        raise ValueError("Row limit exceeded")
                    ids.append(count)
                    for i, val in enumerate(row):
                        val = str(val).strip() if val is not None else ""
                        if len(val) > 8192 or "\x00" in val:
                            raise ValueError("Invalid or oversized cell")
                        if not val:
                            missing[names[i]] += 1
                        values[i].append(val or None)
                    if len(preview) < 12:
                        preview.append([v[-1] for v in values])
                writer.write_table(
                    pa.Table.from_arrays(
                        [
                            pa.array(ids),
                            *(pa.array(v, type=pa.string()) for v in values),
                        ],
                        schema=schema,
                    )
                )
        if not count:
            raise ValueError("No data rows")
        annotations = {}
        with connect(folder) as db:
            for i, name in enumerate(names):
                if name.lower() in {"label", "attack", "attack_cat", "class"}:
                    annotations[name] = db.execute(
                        f"select c{i},count(*) n from read_parquet(?) group by 1 order by n desc limit 20",
                        [str(out)],
                    ).fetchall()
            distinct = db.execute(
                "select count(*) from (select distinct * exclude(source_row) from read_parquet(?))",
                [str(out)],
            ).fetchone()[0]
        return dict(
            annotations=annotations,
            columns=names,
            types=types,
            rows=count,
            missing=dict(missing),
            duplicates=count - distinct,
            preview=preview,
        )
    finally:
        handle.close()


def compatibility(meta, config):
    fields = config["mapping"]
    if any(v not in meta["columns"] for v in fields.values()) or len(
        set(fields.values())
    ) != len(fields):
        raise ValueError("Each mapped field needs a distinct source column")
    minute = config["profile"] == MINUTE
    allowed = set(SIGNALS if minute else FEATURES) | {CLOCK, SESSION}
    annotation_names = {
        "label",
        "attack",
        "attack_count",
        "class",
        "target",
        "attack_cat",
        "attack category",
    }
    if any(v.strip().lower() in annotation_names for v in fields.values()):
        raise ValueError("Ground truth annotation columns cannot be model inputs")
    if fields.keys() - allowed:
        raise ValueError("Unknown field for selected profile")

    def reasons(required):
        return (
            ["Confirm exporter units, directions and flag semantics"]
            if not config["confirmed"]
            else []
        ) + ["Missing " + k for k in required if k not in fields]

    clock_errors = (
        ["Aggregates require minute-end timestamps"]
        if minute and config.get("clock_mode") == "flow_available"
        else []
    )
    return {
        "classification": ["Minute aggregates cannot classify individual flows"]
        if minute
        else reasons(FEATURES),
        "forecasting": clock_errors
        + reasons([*(SIGNALS if minute else FEATURES[:7]), CLOCK])
        + (
            []
            if config["coverage"]
            else ["Confirm complete minute coverage and capture session boundaries"]
        ),
    }


def run(folder, output, config, modes, meta, batch_size=BATCH):
    inspecting = modes == ["inspect"]
    if not inspecting:
        contract_path = Path(__file__).with_name("model_contract.json")
        contract = json.loads(contract_path.read_text(encoding="utf-8-sig"))
        if (
            contract["detector_inputs"] != FEATURES
            or contract["forecast_signals"] != SIGNALS
        ):
            raise ValueError(
                "Deployment input schema differs from the verified model contract"
            )
        for name in ("report.json", "Random forest.pkl", "scaler.pkl", "detector.pkl"):
            with (contract_path.parent / "data" / "models" / name).open(
                "rb"
            ) as artifact:
                if (
                    hashlib.file_digest(artifact, "sha256").hexdigest()
                    != contract["files"][name]
                ):
                    raise ValueError("Deployment artifact integrity check failed")
        model, scaler, detector, threshold = resources()
    fields = config["mapping"]
    minute = config["profile"] == MINUTE
    numeric = SIGNALS if minute else FEATURES
    summary = {
        "rows": meta["rows"],
        "classes": {},
        "forecasts": 0,
        "excluded": 0,
        "invalid_minutes": 0,
    }
    if not inspecting:
        summary["model_contract_sha256"] = hashlib.sha256(
            contract_path.read_bytes()
        ).hexdigest()
    cols = {k: "c" + str(meta["columns"].index(v)) for k, v in fields.items()}
    path = folder / "table.parquet"
    with connect(output) as db:
        db.read_parquet(str(path)).create_view("raw")
        expr = []
        for i, field in enumerate(numeric):
            value = (
                "try_cast(" + cols[field] + " as double)"
                if field in cols
                else "NULL::DOUBLE"
            )
            duration = field in ("Flow Duration", "Mean duration")
            if duration and config["duration_unit"] == "ms":
                value = "(" + value + "*1000)"
            limit = (
                10**10
                if duration
                else 65535
                if field == "Destination Port"
                else 255
                if field == "Protocol"
                else 1
                if field in FEATURES[5:7]
                else 2**53 - 1
            )
            integer = "" if duration else f" and {value}=floor({value})"
            expr.append(
                f"case when {value} between 0 and {limit}{integer} then {value} end as f{i}"
            )
        db.execute(
            "create temp view nums as select *, " + ", ".join(expr) + " from raw"
        )
        summary["invalid_fields"] = {
            name: count
            for name, count in zip(
                numeric,
                db.execute(
                    "select "
                    + ",".join(
                        f"count(*) filter(where f{i} is null)"
                        for i in range(len(numeric))
                    )
                    + " from nums"
                ).fetchone(),
            )
            if name in fields and count
        }
        if inspecting and not minute:
            all_valid = " and ".join(f"f{i} is not null" for i in range(9))
            summary["eligible_flows"] = db.execute(
                "select count(*) from nums where " + all_valid
            ).fetchone()[0]
        if "classification" in modes:
            schema = pa.schema(
                [
                    ("source_row", pa.int64()),
                    ("prediction", pa.string()),
                    ("score", pa.float64()),
                    ("error", pa.string()),
                ]
            )
            reader = db.execute(
                "select source_row,"
                + ",".join(f"f{i}" for i in range(9))
                + " from nums order by source_row"
            ).to_arrow_reader(batch_size)
            counts = Counter()
            with pq.ParquetWriter(output / "flows.parquet", schema) as writer:
                for b in reader:
                    data = b.to_pandas()
                    x = data.iloc[:, 1:].set_axis(FEATURES, axis=1)
                    valid = x.notna().all(axis=1)
                    result = pd.DataFrame(
                        {
                            "source_row": data.source_row,
                            "prediction": None,
                            "score": np.nan,
                            "error": None,
                        }
                    )
                    if valid.any():
                        p = detector.predict_proba(x[valid])
                        labels = detector.classes_[p.argmax(axis=1)]
                        result.loc[valid, "prediction"] = labels
                        result.loc[valid, "score"] = p.max(axis=1)
                        counts.update(labels)
                    result.loc[~valid, "error"] = "Invalid or missing model input"
                    summary["excluded"] += int((~valid).sum())
                    writer.write_table(
                        pa.Table.from_pandas(
                            result, schema=schema, preserve_index=False
                        )
                    )
            summary["classes"] = dict(counts)
        if "forecasting" in modes or (inspecting and CLOCK in cols):
            clock = cols[CLOCK]
            # Explicit ISO wall clock in UTC, reject ambiguous locale dates and offsets.
            ts = f"case when regexp_full_match({clock}, '[0-9]{{4}}-[0-9]{{2}}-[0-9]{{2}}[ T][0-9]{{2}}:[0-9]{{2}}(:[0-9]{{2}}(\\.[0-9]+)?)?Z?') then try_cast({clock} as timestamp) end"
            if not minute and config.get("clock_mode") == "flow_available":
                ts = f"case when {ts}=date_trunc('minute',{ts}) then {ts} else date_trunc('minute',{ts})+interval '1 minute' end"
            session = cols.get(SESSION, "'single'")
            db.execute(
                f"create temp view timed as select *, {ts} as t, {session} as session from nums"
            )
            unknown = db.execute(
                "select count(*) from timed where t is null or session is null or t!=date_trunc('minute',t)"
            ).fetchone()[0]
            summary["unknown_clock_rows"] = unknown
            if unknown:
                summary["forecast_warning"] = (
                    "Unlocatable rows or non-minute timestamps prevent trustworthy window construction"
                )
                return summary
            valid = " and ".join(f"f{i} is not null" for i in range(8 if minute else 7))
            agg = (
                [f"first(f{i})" for i in range(8)]
                if minute
                else ["count(*)", *(f"sum(f{i})" for i in range(1, 7)), "avg(f0)"]
            )
            if minute:
                valid += " and f5<=f0 and f6<=f0 and (f0>0 or (f1+f2+f3+f4+f5+f6+f7)=0)"
            ok = f"bool_and({valid})" + (" and count(*)=1" if minute else "")
            db.execute(
                "create temp table bins as select session,t,"
                + ok
                + " as ok,"
                + ",".join(a + f" as s{i}" for i, a in enumerate(agg))
                + " from timed group by session,t"
            )
            summary["invalid_minutes"], start, end = db.execute(
                "select count(*) filter(where not ok),min(t),max(t) from bins"
            ).fetchone()
            summary["coverage"] = [str(start), str(end)]
            if inspecting:
                summary["eligible_windows"] = db.execute("""
                    select count(*) from (select count(case when ok then 1 end) over
                    (partition by session order by t range between interval '9 minutes' preceding and current row) n from bins)
                    where n=10""").fetchone()[0]
                return summary
            # Compute target coverage in a separate result column, never in the feature matrix.
            query = """select *, count(case when ok then 1 end) over(partition by session order by t range between interval '1 minute' following and interval '5 minutes' following)=5 as observed from bins order by session,t"""
            hist = deque(maxlen=WINDOW)
            prev = None
            schema = pa.schema(
                [
                    ("session", pa.string()),
                    ("issue", pa.string()),
                    ("target", pa.string()),
                    ("flows", pa.float64()),
                    ("risk", pa.float64()),
                    ("alert", pa.bool_()),
                    ("target_observed", pa.bool_()),
                ]
            )
            with pq.ParquetWriter(output / "forecasts.parquet", schema) as writer:
                for b in db.execute(query).to_arrow_reader(batch_size):
                    rows, windows = [], []
                    for s, t, ok, *tail in zip(*(a.to_pylist() for a in b.columns)):
                        if prev != (s, t - timedelta(minutes=1)) or not ok:
                            hist.clear()
                        prev = (s, t)
                        if ok:
                            hist.append(tail[:8])
                        if len(hist) == WINDOW:
                            windows.append(list(hist))
                            rows.append(
                                dict(
                                    session=s,
                                    issue=t.isoformat(),
                                    target=(t + timedelta(minutes=HORIZON)).isoformat(),
                                    flows=tail[0],
                                    target_observed=tail[-1],
                                )
                            )
                    if rows:
                        scores = predict(
                            model, scale(np.array(windows, dtype=np.float32), scaler)
                        )
                        for row, score in zip(rows, scores):
                            row.update(
                                risk=float(score), alert=bool(score >= threshold)
                            )
                        writer.write_table(pa.Table.from_pylist(rows, schema=schema))
                        summary["forecasts"] += len(rows)
    return summary
