"""FastAPI application entry point supporting Electron subprocess and Browser-only SPA mode."""

from __future__ import annotations

import os
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.api.ai_config import ai_config_router
from app.api.routes import router as v1_router
from app.api.social_ops import social_ops_router
from app.api.ws import ws_router

_DEFAULT_FRONTEND_DIST = Path(__file__).resolve().parents[2] / "desktop" / "frontend" / "dist"


def _resolve_frontend_dist(explicit_dist: Path | None = None) -> Path:
    if explicit_dist is not None:
        return explicit_dist
    env_dist = os.environ.get("XORE_FRONTEND_DIST")
    if env_dist:
        return Path(env_dist)
    return _DEFAULT_FRONTEND_DIST


def create_app(frontend_dist: Path | None = None) -> FastAPI:
    app = FastAPI(
        title="Xore AI Phone Controller Backend",
        version="0.2.0",
        description="Local FastAPI + Mobilerun/UI-TARS service for Electron & Browser-only mode.",
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(v1_router)
    app.include_router(ws_router)
    app.include_router(ai_config_router)
    app.include_router(social_ops_router)

    dist_dir = _resolve_frontend_dist(frontend_dist)
    index_file = dist_dir / "index.html"

    if index_file.is_file():
        dist_root = dist_dir.resolve()
        assets_dir = dist_root / "assets"
        if assets_dir.is_dir():
            app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="frontend-assets")

        @app.get("/", include_in_schema=False)
        async def serve_spa_index() -> FileResponse:
            return FileResponse(dist_root / "index.html")

        @app.get("/{full_path:path}", include_in_schema=False)
        async def serve_spa_fallback(full_path: str) -> FileResponse:
            normalized = full_path.lstrip("/\\")
            if normalized == "api" or normalized.startswith("api/"):
                raise HTTPException(status_code=404, detail="API endpoint not found.")

            # Guard against `..` or backslash traversal attempts
            if ".." in normalized or "\\" in full_path:
                return FileResponse(dist_root / "index.html")

            candidate = (dist_root / normalized).resolve()
            if candidate.is_relative_to(dist_root) and candidate.is_file():
                return FileResponse(candidate)

            return FileResponse(dist_root / "index.html")
    else:

        @app.get("/", include_in_schema=False)
        async def root_status() -> JSONResponse:
            return JSONResponse(
                {
                    "service": "xore-backend",
                    "mode": "api-only",
                    "hint": (
                        "Frontend dist not found. Run `npm run build` in `desktop/frontend` "
                        "to enable Browser-only UI at `/`, or open `/docs` for OpenAPI."
                    ),
                }
            )

    return app


app = create_app()
