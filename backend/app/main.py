import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware

from app.config import get_config
from app.services.ws_manager import manager as ws_manager
from app.routes.batches import router as batches_router
from app.routes.files import router as files_router
from app.routes.metrics import router as metrics_router

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(name)s] %(levelname)s: %(message)s")

_worker_task: asyncio.Task | None = None
_feeder_task: asyncio.Task | None = None


def _task_done_callback(task: asyncio.Task):
    global _worker_task
    if task.cancelled():
        return
    exc = task.exception()
    if exc:
        logger.error("Worker task crashed: %s — restarting in 5s", exc, exc_info=exc)
        loop = asyncio.get_event_loop()
        loop.call_later(5, _restart_worker)


def _restart_worker():
    global _worker_task
    from app.services.worker import start_worker
    logger.info("Restarting worker...")
    _worker_task = asyncio.create_task(start_worker())
    _worker_task.add_done_callback(_task_done_callback)


@asynccontextmanager
async def lifespan(app: FastAPI):
    global _worker_task, _feeder_task
    from app.services.worker import start_worker
    from app.services.db_feeder import start_feeder
    _worker_task = asyncio.create_task(start_worker())
    _worker_task.add_done_callback(_task_done_callback)
    _feeder_task = asyncio.create_task(start_feeder())
    logger.info("MinerU batch tool backend started")
    yield
    logger.info("MinerU batch tool backend shutting down")
    for task in (_worker_task, _feeder_task):
        if task and not task.done():
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
    from app.source_db import close_pool
    from app.services import queue_service
    from app.services.gateway import close_clients
    await close_pool()
    await queue_service.close()
    await close_clients()


config = get_config()
app = FastAPI(title="MinerU Batch Tool", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=config.get("app", {}).get("cors_origins", ["*"]),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(batches_router)
app.include_router(files_router)
app.include_router(metrics_router)


@app.get("/health")
async def health():
    return {"status": "ok"}


@app.websocket("/ws/batches/{batch_id}")
async def ws_batch(websocket: WebSocket, batch_id: int):
    await ws_manager.connect_batch(batch_id, websocket)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        ws_manager.disconnect_batch(batch_id, websocket)


@app.websocket("/ws/global")
async def ws_global(websocket: WebSocket):
    await ws_manager.connect_global(websocket)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        ws_manager.disconnect_global(websocket)
