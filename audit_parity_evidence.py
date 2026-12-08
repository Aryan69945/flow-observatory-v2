"""Independent consistency checks against the original columns and preserved packet files."""

import csv
import hashlib
import json
from pathlib import Path

import pandas as pd

OUT = Path("diagnostics/feature_parity")
want = {
    "Protocol",
    "Fwd PSH Flags",
    "Bwd PSH Flags",
    "SYN Flag Count",
    "PSH Flag Count",
}
header = lambda path: [
    s.strip() for s in next(csv.reader(path.open(encoding="latin1")))
]
ref = header(OUT / "v2_raw.csv")
counts = []
for path in sorted(Path("data/csv").rglob("*.csv")):
    n = equal = nonzero = distinct = 0
    for frame in pd.read_csv(
        path,
        usecols=lambda n: n.strip() in want,
        encoding="latin1",
        low_memory=False,
        chunksize=100000,
    ):
        frame.columns = frame.columns.str.strip()
        clean = frame.apply(pd.to_numeric, errors="coerce").dropna()
        n += len(clean)
        equal += int(clean["Fwd PSH Flags"].eq(clean["SYN Flag Count"]).sum())
        nonzero += int(clean["SYN Flag Count"].ne(0).sum())
        distinct += int(
            (
                (clean.Protocol == 6)
                & (clean["PSH Flag Count"] == 1)
                & (clean["SYN Flag Count"] == 0)
            ).sum()
        )
    counts.append(
        dict(
            file=path.name,
            header_matches=header(path) == ref,
            valid=n,
            equal=equal,
            nonzero=nonzero,
            tcp_psh_named_one_syn_named_zero=distinct,
        )
    )
df = pd.DataFrame(counts)
df.to_csv(OUT / "original_column_audit.csv", index=False)
d = pd.read_csv(OUT / "field_comparison.csv")
stats = d.groupby("field").agg(
    matched=("equal", "size"),
    equal=("equal", "sum"),
    mean_signed_difference=("live_minus_historical", "mean"),
)
stats["max_abs_difference"] = d.groupby("field").live_minus_historical.agg(
    lambda v: v.abs().max()
)
stats.to_csv(OUT / "field_stats.csv")
for name, h in json.loads(Path("model_contract.json").read_text(encoding="utf-8-sig"))[
    "files"
].items():
    assert hashlib.sha256((Path("data/models") / name).read_bytes()).hexdigest() == h
print(df.sum(numeric_only=True))
