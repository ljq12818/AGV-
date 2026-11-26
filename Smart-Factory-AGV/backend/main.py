"""后端入口：一键启动 AGV 链路、Modbus 从站、采集与 Web 服务。

运行：python3 -m uvicorn backend.main:app --host 0.0.0.0 --port 8080
"""

import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from . import config
from .api.routes import router
from .comm.agv_link import link
from .comm.modbus_server import start_modbus
from .monitor.collector import run_collector


@asynccontextmanager
async def lifespan(app: FastAPI):
    await link.start()
    modbus_task = asyncio.create_task(start_modbus())
    collector_task = asyncio.create_task(run_collector())
    try:
        yield
    finally:
        modbus_task.cancel()
        collector_task.cancel()
        link.stop()


app = FastAPI(title="AGV 数智化系统（P0）", lifespan=lifespan)
app.include_router(router)
app.mount("/vendor", StaticFiles(directory=config.FRONTEND_DIR / "vendor"), name="vendor")


@app.get("/")
async def index():
    return FileResponse(config.FRONTEND_DIR / "index.html")
