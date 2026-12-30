from __future__ import annotations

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

logger = logging.getLogger("agy-to-web")


def create_app(config: Optional[WebConfig] = None) -> FastAPI:
    cfg = config or WebConfig.from_env()
    ws_hub = ConnectionManager()
    runner_manager = SessionRunnerManager(config=cfg, emit=ws_hub.broadcast)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        logger.info("agy-to-web started on http://%s:%d (auth=%s)", cfg.host, cfg.port, cfg.auth_enabled)
        try:
            yield
        finally:
            await runner_manager.shutdown_all()

    app = FastAPI(
        title="agy-to-web",
        version="0.1.0",
        lifespan=lifespan,
    )
    app.state.config = cfg
    app.state.ws_hub = ws_hub
    app.state.runner_manager = runner_manager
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
