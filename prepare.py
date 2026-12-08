import hashlib
import json
import shutil
import sys
import zipfile
from pathlib import Path

import duckdb
import pandas as pd

ROOT = Path("data")
RAW = ROOT / "original"
CSV = ROOT / "csv"
FEATURES = [
    "Flow Duration",
    "Total Fwd Packets",
    "Total Backward Packets",
    "Total Length of Fwd Packets",
    "Total Length of Bwd Packets",
    "SYN Flag Count",
    "ACK Flag Count",
    "Destination Port",
    "Protocol",
]


def digest(path, algorithm="sha256"):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, algorithm).hexdigest()


def run(source):
    RAW.mkdir(parents=True, exist_ok=True)
    CSV.mkdir(exist_ok=True)
    archive = source / "GeneratedLabelledFlows.zip"
    checksum = archive.with_suffix(".md5")
    expected = checksum.read_text().split()[0].lower()
    if digest(archive, "md5") != expected:
        raise ValueError("Archive checksum mismatch")
    files = []
    with zipfile.ZipFile(archive) as z:
        members = [i for i in z.infolist() if i.filename.endswith(".csv")]
        if shutil.disk_usage(ROOT).free < archive.stat().st_size + 4 * sum(
            i.file_size for i in members
        ):
            raise OSError("Insufficient extraction and processing space")
        for path in (archive, checksum):
            dest = RAW / path.name
            if dest.exists() and digest(dest) != digest(path):
                raise ValueError(f"Conflicting original {dest}")
            if not dest.exists():
                shutil.copy2(path, dest)
        for info in members:
            path = CSV / Path(info.filename).name
            with z.open(info) as inp, path.open("wb") as out:
                shutil.copyfileobj(inp, out)
            files.append(
                dict(
                    name=path.name,
                    member=info.filename,
                    bytes=path.stat().st_size,
                    sha256=digest(path),
                    crc32=f"{info.CRC:08x}",
                )
            )
    manifest = dict(
        source="https://www.unb.ca/cic/datasets/ids-2017.html",
        acquisition="User-supplied archive and checksum",
        archive=archive.name,
        bytes=archive.stat().st_size,
        md5=expected,
        sha256=digest(archive),
        files=files,
    )
    (ROOT / "manifest.json").write_text(json.dumps(manifest, indent=2))
    db = duckdb.connect()
    db.execute("set threads=3")
    db.execute("set memory_limit='3GB'")
    db.execute("set temp_directory='data/temp'")
    counts = []
    parts = []
    seen = set()
    for file in files:
        path = CSV / file["name"]
        frames = []
        stats = dict(
            file=path.name,
            rows=0,
            duplicates=0,
            rejected=0,
            missing={},
            infinite={},
            raw_labels={},
        )
        for frame in pd.read_csv(
            path, encoding="latin1", chunksize=50000, dtype=str, keep_default_na=False
        ):
            frame.columns = frame.columns.str.strip()
            stats["rows"] += len(frame)
            for col in frame:
                values = frame[col].str.strip()
                for field, mask in (
                    ("missing", values.isin(["", "NaN", "nan"])),
                    ("infinite", values.isin(["Infinity", "-Infinity", "inf", "-inf"])),
                ):
                    n = int(mask.sum())
                    if n:
                        stats[field][col] = stats[field].get(col, 0) + n
            for label, n in frame.Label.value_counts().items():
                stats["raw_labels"][label] = stats["raw_labels"].get(label, 0) + int(n)
            keys = pd.util.hash_pandas_object(frame, index=False)
            duplicate = keys.duplicated() | keys.isin(seen)
            seen.update(keys.tolist())
            stats["duplicates"] += int(duplicate.sum())
            frame = frame.loc[~duplicate]
            x = frame[FEATURES].apply(pd.to_numeric, errors="coerce")
            ts = pd.to_datetime(
                frame.Timestamp.str.strip(),
                format="mixed",
                dayfirst=True,
                errors="coerce",
            )
            # Capture sessions run in daylight hours. Afternoon hours wrap to 1..5.
            ts += pd.to_timedelta((ts.dt.hour < 8).astype(int) * 12, unit="h")
            minute_only = frame.Timestamp.str.strip().str.count(":").eq(1)
            end = (
                ts
                + pd.to_timedelta(x["Flow Duration"].clip(0, 10**10), unit="us")
                + pd.to_timedelta(minute_only.map({True: 60, False: 1}), unit="s")
            )
            x["minute"] = end.dt.ceil("min")
            x["label"] = frame.Label.str.strip().str.replace(
                r"Web Attack.*? (Brute Force|XSS|Sql Injection)$",
                r"Web Attack - \1",
                regex=True,
            )
            valid = (
                x[FEATURES].ge(0).all(axis=1)
                & x[FEATURES].lt(float("inf")).all(axis=1)
                & x.minute.notna()
                & x.label.ne("")
                & x["Flow Duration"].le(10**10)
            )
            stats["rejected"] += int((~valid).sum())
            frames.append(x.loc[valid])
        part = pd.concat(frames)
        part.to_parquet(ROOT / (path.stem + ".parquet"), index=False)
        parts.append(str(ROOT / (path.stem + ".parquet")))
        counts.append(stats)
        print(path.name, len(part), flush=True)
    db.from_parquet(parts).order("minute").write_parquet(
        "data/flows.parquet", overwrite=True
    )
    (ROOT / "audit.json").write_text(json.dumps(counts, indent=2))


if __name__ == "__main__":
    run(Path(sys.argv[1]) if len(sys.argv) > 1 else Path.home() / "Downloads")
