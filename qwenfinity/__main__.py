"""Run QWENFINITY:  python -m qwenfinity  (starts the FastAPI control plane)."""

from __future__ import annotations

import os

import uvicorn


def main() -> None:
    host = os.getenv("QWENFINITY_HOST", "127.0.0.1")
    port = int(os.getenv("QWENFINITY_PORT", "8000"))
    uvicorn.run("qwenfinity.api.app:app", host=host, port=port, reload=bool(os.getenv("QWENFINITY_RELOAD")))


if __name__ == "__main__":
    main()
