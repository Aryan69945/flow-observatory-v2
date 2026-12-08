"""Single-user localhost dataset library. Single-worker server is required."""

import asyncio
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field
from starlette.concurrency import run_in_threadpool

from upload_engine import (
    CLOCK,
    FEATURES,
    FLOW,
    MINUTE,
    SESSION,
    SIGNALS,
    compatibility,
    connect,
)

ROOT = Path(os.environ.get("FLOW_UPLOAD_ROOT", "data/uploads")).resolve()
LIMIT = 64 * 2**20
gate = threading.Lock()
router = APIRouter(prefix="/api/datasets")


@contextmanager
def database():
    db = sqlite3.connect(ROOT / "library.sqlite3", timeout=10)
    db.row_factory = sqlite3.Row
    try:
        with db:
            yield db
    finally:
        db.close()


def init():
    ROOT.mkdir(parents=True, exist_ok=True)
    with database() as db:
        db.execute(
            "create table if not exists datasets(id text primary key, name text, size integer, meta text, config text)"
        )
        db.execute(
            "create table if not exists jobs(id text primary key, dataset text, state text, config text, modes text, summary text, error text)"
        )
        db.execute(
            "update jobs set state='failed',error='Server interrupted processing' where state='running'"
        )
        ids = {r[0] for r in db.execute("select id from datasets")}
    for folder in ROOT.iterdir():
        if folder.is_dir() and len(folder.name) == 32:
            if folder.name not in ids:
                shutil.rmtree(folder)
            else:
                for part in folder.glob("*.partial"):
                    shutil.rmtree(part)


class Profile(BaseModel):
    model_config = ConfigDict(extra="forbid")
    profile: Literal["Directional flows v1", "Completed minutes v1"]
    mapping: dict[str, str] = Field(max_length=12)
    confirmed: bool = False
    coverage: bool = False
    clock_mode: Literal["minute_end", "flow_available"] = "minute_end"
    duration_unit: Literal["us", "ms"] = "us"


class Modes(BaseModel):
    modes: list[Literal["classification", "forecasting"]] = Field(
        min_length=1, max_length=2
    )


def get_dataset(key):
    with database() as db:
        r = db.execute("select * from datasets where id=?", [key]).fetchone()
    if not r:
        raise HTTPException(404, "Dataset unavailable")
    doc = dict(r)
    doc.update(json.loads(doc.pop("meta")))
    doc["config"] = json.loads(doc["config"])
    doc["compatibility"] = compatibility(doc, doc["config"])
    quality = doc.get("quality", {})
    if (
        quality.get("eligible_flows") == 0
        and not doc["compatibility"]["classification"]
    ):
        doc["compatibility"]["classification"].append(
            "No flow has all nine valid inputs"
        )
    if not doc["compatibility"]["forecasting"] and (
        quality.get("unknown_clock_rows") or quality.get("eligible_windows") == 0
    ):
        doc["compatibility"]["forecasting"].append(
            quality.get(
                "forecast_warning", "No ten consecutive eligible minutes in one session"
            )
        )
    return doc


def worker(*args):
    result = subprocess.run(
        [
            sys.executable,
            str(Path(__file__).with_name("upload_worker.py")),
            *map(str, args),
        ],
        capture_output=True,
        timeout=300,
    )
    if result.returncode:
        raise ValueError("Processing failed or exceeded resource limits")
    msg = json.loads(result.stdout)
    if "error" in msg:
        raise ValueError(msg["error"])
    return msg


@router.get("")
def listing():
    with database() as db:
        return [
            dict(r)
            for r in db.execute("select id,name,size from datasets order by rowid desc")
        ]


@router.post("", status_code=201)
async def upload(request: Request, name: str = Query(min_length=1, max_length=200)):
    suffix = Path(name).suffix.lower()
    if suffix not in (".csv", ".parquet"):
        raise HTTPException(415, "Choose CSV or Parquet")
    length = request.headers.get("content-length", "0")
    if not length.isdigit() or len(length) > 20:
        raise HTTPException(400, "Invalid content length")
    if int(length) > LIMIT:
        raise HTTPException(413, "Upload exceeds 64 MiB")
    if not gate.acquire(False):
        raise HTTPException(409, "Another upload or analysis is active")
    key = uuid4().hex
    folder = ROOT / key
    saved = False
    try:
        if (
            shutil.disk_usage(ROOT).free < 2 * 1024**3
            or sum(p.stat().st_size for p in ROOT.rglob("*") if p.is_file())
            > 4 * 1024**3
        ):
            raise HTTPException(507, "Insufficient upload storage")
        folder.mkdir()
        size = 0
        async with asyncio.timeout(120):
            with (folder / "source").open("wb") as out:
                async for part in request.stream():
                    size += len(part)
                    if size > LIMIT:
                        raise HTTPException(413, "Upload exceeds 64 MiB")
                    await run_in_threadpool(out.write, part)
        meta = await run_in_threadpool(worker, "inspect", folder, suffix)
        profile = MINUTE if set(SIGNALS) <= set(meta["columns"]) else FLOW
        names = SIGNALS if profile == MINUTE else FEATURES
        mapping = {n: n for n in names if n in meta["columns"]}
        for field, candidates in [
            (CLOCK, ["minute", CLOCK]),
            (SESSION, ["session", SESSION]),
        ]:
            for n in candidates:
                if n in meta["columns"]:
                    mapping[field] = n
                    break
        config = Profile(profile=profile, mapping=mapping).model_dump()
        with database() as db:
            db.execute(
                "insert into datasets values(?,?,?,?,?)",
                [key, name, size, json.dumps(meta), json.dumps(config)],
            )
        saved = True
        return get_dataset(key)
    except (ValueError, TimeoutError, subprocess.TimeoutExpired) as e:
        raise HTTPException(422, str(e) or "Upload timed out") from e
    finally:
        if not saved:
            shutil.rmtree(folder, ignore_errors=True)
        gate.release()


@router.get("/{did}")
def detail(did: UUID):
    doc = get_dataset(did.hex)
    with database() as db:
        doc["jobs"] = [
            {**dict(r), "modes": json.loads(r["modes"])}
            for r in db.execute(
                "select id,state,error,modes from jobs where dataset=? order by rowid desc",
                [did.hex],
            )
        ]
    return doc


@router.get("/{did}/preview")
def preview(did: UUID):
    d = get_dataset(did.hex)
    return {"columns": d["columns"], "rows": d["preview"]}


@router.put("/{did}/profile")
def profile(did: UUID, body: Profile):
    d = get_dataset(did.hex)
    cfg = body.model_dump()
    try:
        compatibility(d, cfg)
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    if not gate.acquire(False):
        raise HTTPException(409, "Another processing operation is active")
    folder = ROOT / did.hex
    part = folder / (uuid4().hex + ".partial")
    try:
        get_dataset(did.hex)
        part.mkdir()
        spec = dict(
            config=cfg,
            modes=["inspect"],
            meta={"columns": d["columns"], "rows": d["rows"]},
        )
        (part / "contract.json").write_text(json.dumps(spec))
        quality = worker("analyse", folder, part)
        with database() as db:
            meta = json.loads(
                db.execute(
                    "select meta from datasets where id=?", [did.hex]
                ).fetchone()[0]
            )
            meta["quality"] = quality
            db.execute(
                "update datasets set config=?,meta=? where id=?",
                [json.dumps(cfg), json.dumps(meta), did.hex],
            )
    except (ValueError, subprocess.TimeoutExpired) as e:
        raise HTTPException(422, str(e)) from e
    finally:
        shutil.rmtree(part, ignore_errors=True)
        gate.release()
    return get_dataset(did.hex)


@router.get("/{did}/compatibility")
def checks(did: UUID):
    return get_dataset(did.hex)["compatibility"]


def process(key, jid):
    folder = ROOT / key
    part = folder / (jid + ".partial")
    try:
        summary = worker("analyse", folder, part)
        part.rename(folder / jid)
        with database() as db:
            db.execute(
                "update jobs set state='complete',summary=? where id=?",
                [json.dumps(summary), jid],
            )
    except Exception as e:
        shutil.rmtree(part, ignore_errors=True)
        with database() as db:
            db.execute(
                "update jobs set state='failed',error=? where id=?", [str(e)[:300], jid]
            )
    finally:
        gate.release()


@router.post("/{did}/analyses", status_code=202)
def analyse(did: UUID, body: Modes):
    if not gate.acquire(False):
        raise HTTPException(409, "Another upload or analysis is active")
    jid = uuid4().hex
    part = ROOT / did.hex / (jid + ".partial")
    try:
        d = get_dataset(did.hex)
        reasons = [s for mode in body.modes for s in d["compatibility"][mode]]
        if reasons:
            raise HTTPException(422, ". ".join(reasons))
        part.mkdir()
        spec = dict(
            config=d["config"],
            meta={"columns": d["columns"], "rows": d["rows"]},
            modes=body.modes,
        )
        (part / "contract.json").write_text(json.dumps(spec))
        with database() as db:
            db.execute(
                "insert into jobs values(?,?,'running',?,?,null,null)",
                [jid, did.hex, json.dumps(d["config"]), json.dumps(body.modes)],
            )
        threading.Thread(target=process, args=(did.hex, jid), daemon=True).start()
    except BaseException:
        shutil.rmtree(part, ignore_errors=True)
        gate.release()
        raise
    return {"id": jid, "state": "running"}


@router.get("/{did}/analyses/{jid}")
def job(did: UUID, jid: UUID):
    with database() as db:
        r = db.execute(
            "select * from jobs where dataset=? and id=?", [did.hex, jid.hex]
        ).fetchone()
    if not r:
        raise HTTPException(404, "Analysis unavailable")
    d = dict(r)
    for k in ["config", "modes", "summary"]:
        d[k] = json.loads(d[k]) if d[k] else None
    return d


@router.get("/{did}/analyses/{jid}/{kind}")
def results(
    did: UUID,
    jid: UUID,
    kind: Literal["flows", "forecasts", "analytics"],
    offset: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=250),
):
    j = job(did, jid)
    if j["state"] != "complete":
        raise HTTPException(409, "Results unavailable until completion")
    if kind == "analytics":
        return j["summary"]
    if ("classification" if kind == "flows" else "forecasting") not in j["modes"]:
        raise HTTPException(404, "This analysis did not request that model")
    path = ROOT / did.hex / jid.hex / (kind + ".parquet")
    if not path.exists():
        return []
    with connect(path.parent) as db:
        return (
            db.execute(
                "select * from read_parquet(?) limit ? offset ?",
                [str(path), limit, offset],
            )
            .to_arrow_table()
            .to_pylist()
        )


@router.delete("/{did}")
def delete(did: UUID):
    if not gate.acquire(False):
        raise HTTPException(409, "Processing active")
    try:
        get_dataset(did.hex)
        with database() as db:
            db.execute("delete from jobs where dataset=?", [did.hex])
            db.execute("delete from datasets where id=?", [did.hex])
        shutil.rmtree(ROOT / did.hex)
        return {"deleted": did.hex}
    finally:
        gate.release()


@router.get("/{did}/analyses/{jid}/replay/minutes")
def replay_minutes(
    did: UUID,
    jid: UUID,
    offset: int = Query(0, ge=0),
    limit: int = Query(120, ge=1, le=250),
):
    """Align saved results to the source clock, including origins before the first forecast."""
    analysis = job(did, jid)
    if analysis["state"] != "complete":
        raise HTTPException(409, "Analysis is still processing")
    cfg = analysis["config"]
    mapping = cfg["mapping"]
    if not cfg["coverage"] or CLOCK not in mapping:
        raise HTTPException(
            422,
            "Confirm a minute or flow availability clock and coverage, then run a new analysis.",
        )
    folder = ROOT / did.hex
    output = folder / jid.hex
    fields = get_dataset(did.hex)["columns"]

    def column(field):
        return "c" + str(fields.index(mapping[field]))

    session = column(SESSION) if SESSION in mapping else "'single'"
    clock = "try_cast(" + column(CLOCK) + " as timestamp)"
    if cfg.get("clock_mode") == "flow_available":
        clock = f"case when {clock}=date_trunc('minute',{clock}) then {clock} else date_trunc('minute',{clock})+interval '1 minute' end"
    agg = (
        "count(*)"
        if cfg["profile"] == FLOW
        else f"case when count(*)=1 then first(try_cast({column('Flows')} as bigint)) end"
    )
    with connect(output) as db:
        db.read_parquet(str(folder / "table.parquet")).create_view("raw")
        db.execute(
            f"create temp view timed as select source_row,{session} as session,{clock} as minute,* exclude(source_row) from raw"
        )
        if db.execute(
            "select count(*) from timed where minute is null or session is null or minute!=date_trunc('minute',minute)"
        ).fetchone()[0]:
            raise HTTPException(
                422, "Some records have an unknown capture time or session."
            )
        join = ""
        counts = "NULL::bigint as detected, NULL::bigint as classified"
        if "classification" in analysis["modes"]:
            db.read_parquet(str(output / "flows.parquet")).create_view("predictions")
            join = "left join predictions using(source_row)"
            counts = "count(*) filter(where prediction!='BENIGN') as detected,count(prediction) as classified"
        db.execute(
            f"create temp view bins as select session,minute,{agg} as flows,{counts} from timed {join} group by session,minute"
        )
        forecast_join = ""
        risk = "null::double as risk,null::varchar as target,null::boolean as alert"
        if (output / "forecasts.parquet").exists():
            db.read_parquet(str(output / "forecasts.parquet")).create_view("scores")
            forecast_join = "left join scores f on f.session=b.session and cast(f.issue as timestamp)=b.minute"
            risk = "f.risk,f.target,f.alert"
        return (
            db.execute(
                f"select b.*,{risk} from bins b {forecast_join} order by b.session,b.minute limit ? offset ?",
                [limit, offset],
            )
            .to_arrow_table()
            .to_pylist()
        )


