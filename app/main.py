import asyncio
import secrets
from contextlib import asynccontextmanager
from typing import Annotated

import redis.asyncio as aioredis
from fastapi import Depends, FastAPI, Header, HTTPException
from pydantic import BaseModel, Field

from . import config
from .manager import SimulationManager

r = aioredis.Redis(
    host=config.REDIS_HOST,
    port=config.REDIS_PORT,
    db=config.REDIS_DB,
    password=config.REDIS_PASSWORD,
    ssl=config.REDIS_SSL,
    decode_responses=True,
)
manager = SimulationManager(r)


@asynccontextmanager
async def lifespan(app: FastAPI):
    await r.ping()
    watchdog = asyncio.create_task(manager.watchdog())
    try:
        yield
    finally:
        watchdog.cancel()
        try:
            await watchdog
        except asyncio.CancelledError:
            pass
        finally:
            try:
                await manager.stop()
            finally:
                await r.aclose()


app = FastAPI(title="GPS Simulator", lifespan=lifespan)


def require_key(x_sim_key: str = Header(default="")) -> None:
    supplied_key = x_sim_key.encode("utf-8")
    expected_key = config.SIM_API_KEY.encode("utf-8")
    if not secrets.compare_digest(supplied_key, expected_key):
        raise HTTPException(status_code=401, detail="Invalid key")


class StartRequest(BaseModel):
    trackerIds: list[Annotated[int, Field(gt=0)]] = Field(min_length=1, max_length=20)
    intervalSeconds: int = Field(default=60, ge=10, le=300)


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/simulation/start", dependencies=[Depends(require_key)])
async def start(req: StartRequest) -> dict:
    await manager.start(req.trackerIds, req.intervalSeconds)
    return manager.status()


@app.post("/simulation/keepalive", dependencies=[Depends(require_key)])
async def keepalive() -> dict[str, bool]:
    manager.keepalive()
    return {"ok": True}


@app.post("/simulation/stop", dependencies=[Depends(require_key)])
async def stop() -> dict:
    await manager.stop()
    return manager.status()


@app.get("/simulation/status", dependencies=[Depends(require_key)])
async def status() -> dict:
    return manager.status()
