from contextlib import asynccontextmanager
from upload_api import router as upload_router, init as init_uploads
from live_capture import demo, router as capture_router
import logging
import sqlite3
from pathlib import Path

from fastapi import FastAPI, HTTPException, UploadFile, WebSocket
from fastapi.middleware.cors import CORSMiddleware
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env")
    database_path: Path = Path("data/workspace.sqlite3")
    cors_origins: list[str] = ["http://127.0.0.1:5173", "http://localhost:5173"]
    log_level: str = "INFO"


settings = Settings()
logger = logging.getLogger("uvicorn.error")
logger.setLevel(settings.log_level.upper())
@asynccontextmanager
async def lifespan(app):
    init_uploads()
    try:
        yield
    finally:
        await demo.stop()

app = FastAPI(title="Cybersecurity workspace", lifespan=lifespan)
app.include_router(capture_router)
app.include_router(upload_router)
app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins,
                   allow_methods=["GET", "POST", "PUT", "DELETE"], allow_headers=["Content-Type"])


@app.get("/api/health")
def health():
    settings.database_path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(settings.database_path)
    try:
        connection.execute("SELECT 1").fetchone()
    finally:
        connection.close()
    return {"status": "ready"}


@app.post("/api/uploads")
async def inspect_upload(file: UploadFile):
    if file.size is None or file.size > 16 * 1024 * 1024:
        raise HTTPException(413, "Maximum upload size is 16 MiB")
    logger.info("Inspected upload of %d bytes", file.size)
    return {"bytes": file.size}


@app.websocket("/api/ws")
async def socket(websocket: WebSocket):
    await websocket.accept()
    await websocket.send_json({"status": "ready"})
    await websocket.close()

from replay import router as replay_router

app.include_router(replay_router)


from upload_limits import UploadLimits
app.add_middleware(UploadLimits)
