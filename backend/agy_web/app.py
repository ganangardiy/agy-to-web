from __future__ import annotations

import asyncio
import logging
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Optional

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .api.routes import router as api_router
from .api.ws import ConnectionManager
from .config import WebConfig
from .core.runner import SessionRunnerManager
from .core.sessions import invalidate_sessions_cache
from .core.status import ensure_agy_server_running, fast_probe_agy_server
from .core.updater import get_update_status, perform_update
from .core.workspaces import WorkspaceStore

logger = logging.getLogger("agy-to-web")


def create_app(config: Optional[WebConfig] = None) -> FastAPI:
    cfg = config or WebConfig.from_env()
    ws_hub = ConnectionManager()
    runner_manager = SessionRunnerManager(config=cfg, emit=ws_hub.broadcast)
    workspace_store = WorkspaceStore()

    app.state.server_recovering = False

    async def _agy_watchdog() -> None:
        # Fast probe is <2ms (PID + TCP socket), so polling every 10s uses ~0% CPU
        probe_interval = min(10, max(5, cfg.watchdog_interval))
        recovery_cooldown = max(25.0, float(cfg.watchdog_interval))
        last_recovery_attempt = 0.0
        last_reported_running: Optional[bool] = None
        await asyncio.sleep(2.0)
        while True:
            try:
                ok, reason = fast_probe_agy_server(cfg.brain_dir)
                if ok:
                    if last_reported_running is False:
                        await ws_hub.broadcast(
                            {
                                "type": "server.status",
                                "running": True,
                                "recovering": False,
                                "reason": reason,
                            }
                        )
                    last_reported_running = True
                else:
                    last_reported_running = False
                    now = time.time()
                    if (now - last_recovery_attempt) >= recovery_cooldown and not app.state.server_recovering:
                        last_recovery_attempt = now
                        app.state.server_recovering = True
                        logger.warning("Watchdog detected unhealthy agy server: %s", reason)
                        await ws_hub.broadcast(
                            {
                                "type": "server.status",
                                "running": False,
                                "recovering": True,
                                "reason": reason,
                            }
                        )
                        try:
                            recovered, rec_msg = await ensure_agy_server_running(cfg.agy_bin, cfg.brain_dir)
                        finally:
                            app.state.server_recovering = False

                        last_reported_running = recovered
                        await ws_hub.broadcast(
                            {
                                "type": "server.status",
                                "running": recovered,
                                "recovering": False,
                                "reason": rec_msg,
                            }
                        )
                        if recovered:
                            invalidate_sessions_cache()
                            await ws_hub.broadcast({"type": "session.list_updated"})
                    else:
                        await ws_hub.broadcast(
                            {
                                "type": "server.status",
                                "running": False,
                                "recovering": bool(app.state.server_recovering),
                                "reason": reason,
                            }
                        )
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("Watchdog check error")
            await asyncio.sleep(probe_interval)

    async def _auto_updater() -> None:
        interval = max(300, cfg.auto_update_interval)
        await asyncio.sleep(60.0)
        while True:
            try:
                if not runner_manager.running_conversation_ids():
                    info = await get_update_status(fetch_remote=True)
                    if info.get("update_available") and not info.get("dirty"):
                        logger.info(
                            "Auto-update: %d new commit(s) found (%s -> %s); updating...",
                            info.get("behind", 0),
                            info.get("current_commit", ""),
                            info.get("latest_commit", ""),
                        )
                        res = await perform_update(restart_self=True)
                        if res.get("updated"):
                            return
                        logger.warning("Auto-update skipped/failed: %s", res.get("message", ""))
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("Auto-update loop error")
            await asyncio.sleep(interval)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        logger.info("agy-to-web started on http://%s:%d (auth=%s)", cfg.host, cfg.port, cfg.auth_enabled)
        watchdog_task: Optional[asyncio.Task] = None
        updater_task: Optional[asyncio.Task] = None
        if cfg.watchdog_interval > 0:
            watchdog_task = asyncio.create_task(_agy_watchdog())
        if cfg.auto_update_interval > 0:
            updater_task = asyncio.create_task(_auto_updater())
        try:
            yield
        finally:
            for task in (watchdog_task, updater_task):
                if task is not None:
                    task.cancel()
                    try:
                        await task
                    except asyncio.CancelledError:
                        pass
            await runner_manager.shutdown_all()

    app = FastAPI(
        title="agy-to-web",
        version="0.1.0",
        lifespan=lifespan,
    )
    app.state.config = cfg
    app.state.ws_hub = ws_hub
    app.state.runner_manager = runner_manager
    app.state.workspace_store = workspace_store
    app.state.started_at = time.time()

    app.add_middleware(GZipMiddleware, minimum_size=1024)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "http://localhost:5173",
            "http://127.0.0.1:5173",
        ],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(api_router)

    static_path = Path(cfg.static_dir)
    if static_path.is_dir():
        assets_dir = static_path / "assets"
        if assets_dir.is_dir():
            app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

        @app.get("/{full_path:path}")
        async def serve_spa(full_path: str):
            if full_path.startswith(("api/", "ws")):
                return {"detail": "Not Found"}
            candidate = (static_path / full_path).resolve()
            if full_path and candidate.is_file():
                try:
                    candidate.relative_to(static_path.resolve())
                    return FileResponse(str(candidate))
                except ValueError:
                    pass
            index_file = static_path / "index.html"
            if index_file.is_file():
                return FileResponse(str(index_file))
            return {"status": "ok", "message": "Frontend belum di-build. Jalankan `npm run build` di frontend/."}

    return app
