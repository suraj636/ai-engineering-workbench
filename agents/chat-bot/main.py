"""Entry point so `python main.py` just works."""
from __future__ import annotations

import uvicorn

from app.config import get_settings


def run() -> None:
    """Launch uvicorn with settings from .env."""
    settings = get_settings()
    uvicorn.run(
        "app.main:app",
        host=settings.host,
        port=settings.port,
        reload=False,
    )


if __name__ == "__main__":
    run()
