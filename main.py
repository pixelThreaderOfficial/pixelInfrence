"""Root entrypoint allowing `uv run main.py` to start the FastAPI gateway."""

from __future__ import annotations

import os

import uvicorn

from gateway.main import app


def run() -> None:
    """Start the Uvicorn server for local development or direct execution."""
    host = os.getenv("HOST", "0.0.0.0")
    port = int(os.getenv("PORT", "8000"))
    app_env = os.getenv("APP_ENV", "development").strip().lower()
    reload_enabled = app_env == "development"
    uvicorn.run("gateway.main:app", host=host, port=port, reload=reload_enabled)


if __name__ == "__main__":
    run()
