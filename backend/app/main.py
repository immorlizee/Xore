"""FastAPI application entry point for AI Phone Controller."""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import router as v1_router


def create_app() -> FastAPI:
    app = FastAPI(
        title="AI Phone Controller Backend",
        version="0.1.0",
        description="Local FastAPI + Mobilerun control service managed by Electron.",
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(v1_router)
    return app


app = create_app()
