"""Standalone loopback demonstration bank. Run one Uvicorn worker."""

from collections import deque
import hashlib
import hmac
import json
import os
import secrets
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

import jwt
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import Boolean, Integer, String, Text, create_engine, select, text
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column

ROOT = Path(os.environ.get("BANK_HOME", "data/banking"))
ROOT.mkdir(parents=True, exist_ok=True)
engine = create_engine(
    "sqlite:///" + (ROOT / "bank.sqlite").resolve().as_posix(),
    connect_args={"timeout": 10},
)


class Base(DeclarativeBase):
    pass


class Account(Base):
    __tablename__ = "accounts"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String, unique=True)
    password: Mapped[str]
    role: Mapped[str]
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    cents: Mapped[int] = mapped_column(Integer, default=10000)


class Transfer(Base):
    __tablename__ = "transfers"
    id: Mapped[int] = mapped_column(primary_key=True)
    sender: Mapped[int]
    recipient: Mapped[int]
    cents: Mapped[int]
    nonce: Mapped[str] = mapped_column(String, unique=True)


class Event(Base):
    __tablename__ = "events"
    id: Mapped[int] = mapped_column(primary_key=True)
    actor: Mapped[str]
    started: Mapped[float]
    ended: Mapped[float]
    status: Mapped[int]
    document: Mapped[str] = mapped_column(Text)


def secret(name):
    path = ROOT / name
    if not path.exists():
        with path.open("x", encoding="ascii") as f:
            f.write(secrets.token_urlsafe(32))
    return path.read_text().strip()


def digest(password, salt):
    return hashlib.scrypt(
        password.encode(), salt=bytes.fromhex(salt), n=16384, r=8, p=1
    ).hex()


def hashed(password):
    salt = secrets.token_hex(16)
    return salt + ":" + digest(password, salt)


@asynccontextmanager
async def lifespan(app):
    with engine.begin() as c:
        c.exec_driver_sql("PRAGMA journal_mode=WAL")
    Base.metadata.create_all(engine)
    app.state.key = secret("jwt.key")
    with Session(engine) as s, s.begin():
        if not s.scalar(select(Account).where(Account.role == "admin")):
            s.add(
                Account(
                    name="admin",
                    role="admin",
                    password=hashed(secret("admin-password.txt")),
                )
            )
    yield


app = FastAPI(title="Juniper Demo Bank", lifespan=lifespan)


def db():
    with Session(engine) as s:
        yield s


def identity(r: Request, s=Depends(db, scope="function")):
    try:
        token = r.headers.get("authorization", "").split()
        if len(token) != 2 or token[0].lower() != "bearer":
            raise ValueError()
        claims = jwt.decode(
            token[1], app.state.key, algorithms=["HS256"], audience="juniper"
        )
        a = s.get(Account, int(claims["sub"]))
        if not a or not a.enabled:
            raise ValueError()
    except (jwt.InvalidTokenError, ValueError, KeyError):
        raise HTTPException(401, "Sign in required")
    r.state.actor = f"account-{a.id}"
    r.state.uid = a.id
    return a


def admin(a=Depends(identity)):
    if a.role != "admin":
        raise HTTPException(403, "Administrator access required")
    return a


class Credentials(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=8, max_length=128)


class Payment(BaseModel):
    recipient: int = Field(gt=0)
    cents: int = Field(ge=1, le=10000000)
    request_id: str = Field(min_length=8, max_length=80)


def account(a):
    return dict(id=a.id, name=a.name, role=a.role, cents=a.cents, enabled=a.enabled)


# One event-loop worker owns this bounded preview quota.
preview_slots = deque(maxlen=3)


@app.get("/v1/demo/statement-preview")
async def statement_preview():
    now = time.monotonic()
    while preview_slots and now - preview_slots[0] >= 10:
        preview_slots.popleft()
    if len(preview_slots) == 3:
        raise HTTPException(429, "Demo preview quota reached", headers={"Retry-After":"10"})
    preview_slots.append(now)
    return {"preview": "Sample statement", "currency": "demo units"}


class TransferReference(BaseModel):
    reference: str = Field(min_length=1, max_length=32, pattern=r"^[A-Za-z0-9-]+$")


@app.post("/v1/demo/check-reference")
def check_reference(data: TransferReference):
    """Validate a demo payment reference without storing it or moving funds."""
    return {"valid": True}


@app.get("/health", include_in_schema=False)
def health():
    return {"service": "juniper-bank"}


@app.post("/v1/demo/signup-preview")
def signup_preview(data: Credentials):
    """Validate a demo registration form without creating an account."""
    return {"valid": True}


@app.get("/bank-scenarios/{scenario}")
def scenario_replay(scenario: Literal["normal", "ddos", "guessing", "web"]):
    path = Path(__file__).with_name("recordings") / (scenario + ".json")
    if not path.is_file():
        raise HTTPException(503, "Scenario recording unavailable")
    return FileResponse(path, media_type="application/json")


@app.get("/", include_in_schema=False)
def home():
    return FileResponse(Path(__file__).with_name("bank.html"))


@app.post("/v1/login")
def login(data: Credentials, r: Request, s=Depends(db, scope="function")):
    a = s.scalar(select(Account).where(Account.name == data.name))
    if not a or not a.enabled:
        raise HTTPException(401, "Invalid credentials")
    salt, check = a.password.split(":")
    if not hmac.compare_digest(check, digest(data.password, salt)):
        raise HTTPException(401, "Invalid credentials")
    r.state.actor = f"account-{a.id}"
    return dict(
        token=jwt.encode(
            dict(sub=str(a.id), aud="juniper", exp=int(time.time()) + 3600),
            app.state.key,
            algorithm="HS256",
        ),
        account=account(a),
    )


@app.post("/v1/accounts", status_code=201)
def create(data: Credentials, a=Depends(admin), s=Depends(db, scope="function")):
    s.execute(text("BEGIN IMMEDIATE"))
    if s.scalar(select(Account.id).where(Account.name == data.name)):
        raise HTTPException(409, "Username taken")
    user = Account(name=data.name, password=hashed(data.password), role="holder")
    s.add(user)
    s.commit()
    return account(user)


@app.get("/v1/accounts/{uid}")
def balance(uid: int, a=Depends(identity), s=Depends(db, scope="function")):
    if uid != a.id and a.role != "admin":
        raise HTTPException(403, "Account access denied")
    other = s.get(Account, uid)
    if not other:
        raise HTTPException(404, "Unknown account")
    return account(other)


@app.post("/v1/accounts/{uid}/disable")
def disable(uid: int, a=Depends(admin), s=Depends(db, scope="function")):
    user = s.get(Account, uid)
    if not user or user.role == "admin":
        raise HTTPException(409, "Select an account holder")
    user.enabled = False
    s.commit()
    return account(user)


@app.get("/v1/ledger")
def ledger(a=Depends(identity), s=Depends(db, scope="function")):
    q = select(Transfer)
    if a.role != "admin":
        q = q.where((Transfer.sender == a.id) | (Transfer.recipient == a.id))
    return [
        dict(id=t.id, sender=t.sender, recipient=t.recipient, cents=t.cents)
        for t in s.scalars(q.order_by(Transfer.id.desc()).limit(100))
    ]


@app.post("/v1/transfers")
def transfer(p: Payment, a=Depends(identity), s=Depends(db, scope="function")):
    s.execute(text("BEGIN IMMEDIATE"))
    s.refresh(a)
    key = f"{a.id}:{p.request_id}"
    old = s.scalar(select(Transfer).where(Transfer.nonce == key))
    if old:
        if (old.recipient, old.cents) != (p.recipient, p.cents):
            raise HTTPException(409, "Request ID already used")
        return dict(transfer=old.id)
    target = s.get(Account, p.recipient)
    if not target or not target.enabled or target.role != "holder" or target.id == a.id:
        raise HTTPException(422, "Invalid recipient")
    if not a.enabled or a.role != "holder" or a.cents < p.cents:
        raise HTTPException(409, "Transfer unavailable")
    a.cents -= p.cents
    target.cents += p.cents
    entry = Transfer(sender=a.id, recipient=target.id, cents=p.cents, nonce=key)
    s.add(entry)
    s.commit()
    return dict(transfer=entry.id)


@app.middleware("http")
async def observe(r: Request, call_next):
    if not r.url.path.startswith("/v1/"):
        return await call_next(r)
    started = time.time()
    body = bytearray()
    async for chunk in r.stream():
        body.extend(chunk)
        if len(body) > 16384:
            return JSONResponse({"detail": "Body limit is 16 KiB"}, status_code=413)
    # Starlette replays the cached body to the endpoint.
    r._body = bytes(body)
    result = await call_next(r)
    try:
        fields = json.loads(body) if body else {}
    except (ValueError, RecursionError):
        fields = None
    fields = fields if isinstance(fields, dict) else {}
    route = getattr(r.scope.get("route"), "path", "unknown")
    cents = fields.get("cents")
    amount = (
        ("large" if cents >= 10000 else "small" if cents > 0 else "invalid")
        if type(cents) is int
        else "absent"
    )
    uid = r.path_params.get("uid")
    doc = dict(
        method=r.method,
        route=route,
        owner=("self" if str(uid) == str(getattr(r.state, "uid", "")) else "other")
        if uid is not None
        else "na",
        json_fields=sorted(
            set(fields) & {"name", "password", "recipient", "cents", "request_id"}
        ),
        extra_fields=len(
            set(fields) - {"name", "password", "recipient", "cents", "request_id"}
        ),
        body_bytes=len(body),
        amount=amount,
        query_fields=len(r.query_params.multi_items()),
        json_media=r.headers.get("content-type", "").partition(";")[0]
        == "application/json",
        bearer=r.headers.get("authorization", "").lower().startswith("bearer "),
    )
    with Session(engine) as s, s.begin():
        s.add(
            Event(
                actor=getattr(r.state, "actor", "anonymous-local"),
                started=started,
                ended=time.time(),
                status=result.status_code,
                document=json.dumps(doc),
            )
        )
    return result
