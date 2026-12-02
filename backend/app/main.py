import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import config
from .api.routes import router
from .calibration.machine import CalibrationError
from .database import db, seed
from .serial_io import manager, simulator
from .services import backup, snapshot
from .services.hub import hub


@asynccontextmanager
async def lifespan(app: FastAPI):
    db.init_db()
    seed.seed()
    hub.loop = asyncio.get_running_loop()
    try:
        backup.backup_now()
    except Exception as e:  # noqa
        print("startup backup failed:", e)
    backup.start_periodic()
    if config.MODE == "simulation":
        simulator.connect_all()
    else:
        manager.start_all()
    yield
    manager.stop_all()


app = FastAPI(title="토크렌치 교정 자동화 시스템", lifespan=lifespan)


@app.exception_handler(CalibrationError)
async def calibration_error_handler(_, exc: CalibrationError):
    return JSONResponse({"code": exc.code, "message": exc.message, "data": exc.data}, status_code=exc.status)


app.include_router(router)


@app.websocket("/ws")
async def ws(websocket: WebSocket):
    await websocket.accept()
    hub.clients.add(websocket)
    try:
        def snap():
            with db.read() as conn:
                return snapshot.all_snapshots(conn)
        from starlette.concurrency import run_in_threadpool
        await websocket.send_json({"type": "snapshot", "devices": await run_in_threadpool(snap)})
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        pass
    finally:
        hub.clients.discard(websocket)


_dist = config.ROOT / "frontend" / "dist"
if _dist.exists():
    app.mount("/assets", StaticFiles(directory=_dist / "assets"), name="assets")

    @app.get("/{path:path}")
    def spa(path: str):
        root = _dist.resolve()
        f = (root / path).resolve()
        # dist 밖으로 벗어나는 경로(../ 등)는 무시하고 index.html 로 대체
        if path and f.is_file() and f.is_relative_to(root):
            return FileResponse(f)
        return FileResponse(root / "index.html")
