"""QWENFINITY FastAPI application — the enterprise control plane.

Mounts every track module behind one API, exposes gateway telemetry + health +
the Alibaba Cloud proof endpoint, and serves the single-page control center.
Run with:  uvicorn qwenfinity.api.app:app --reload  (or python -m qwenfinity)
"""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .. import __version__
from ..config import settings
from . import (
    routes_autopilot,
    routes_cortex,
    routes_edge,
    routes_guardian,
    routes_orchestrator,
    routes_platform,
    routes_senate,
    routes_studio,
)

_WEB_DIR = Path(__file__).resolve().parent.parent.parent / "web"

app = FastAPI(
    title="QWENFINITY — Autonomous Enterprise Nervous System on Qwen Cloud",
    version=__version__,
    description=(
        "One enterprise agent suite unifying all five Qwen Cloud hackathon tracks "
        "(MemoryAgent, Agent Society, Autopilot, AI Showrunner, EdgeAgent) on a "
        "provider-abstracted Qwen Cloud model plane (Alibaba Cloud DashScope, OpenAI & "
        "Anthropic compatible)."
    ),
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

for module in (
    routes_platform,
    routes_orchestrator,
    routes_guardian,
    routes_cortex,
    routes_senate,
    routes_autopilot,
    routes_studio,
    routes_edge,
):
    app.include_router(module.router)


@app.get("/api")
async def api_index():
    return {
        "service": "QWENFINITY",
        "version": __version__,
        "tagline": "The Autonomous Enterprise Nervous System on Qwen Cloud",
        "modules": {
            "orchestrator": {"role": "Conductor", "base": "/api/orchestrator"},
            "cortex": {"track": "MemoryAgent", "base": "/api/cortex"},
            "senate": {"track": "Agent Society", "base": "/api/senate"},
            "autopilot": {"track": "Autopilot Agent", "base": "/api/autopilot"},
            "studio": {"track": "AI Showrunner", "base": "/api/studio"},
            "edge": {"track": "EdgeAgent", "base": "/api/edge"},
        },
        "platform": {
            "health": "/api/health",
            "telemetry": "/api/telemetry",
            "config": "/api/config",
            "alibaba_cloud_proof": "/api/proof/alibaba-cloud",
            "docs": "/docs",
        },
        "providers_enabled": {
            "dashscope": settings.dashscope_enabled,
            "force_mock": settings.force_mock,
        },
    }


# ------------------------------ dashboard ------------------------------ #
if _WEB_DIR.exists():
    app.mount("/assets", StaticFiles(directory=str(_WEB_DIR / "assets")), name="assets")

    @app.get("/")
    async def index():
        idx = _WEB_DIR / "index.html"
        if idx.exists():
            return FileResponse(str(idx))
        return JSONResponse({"service": "QWENFINITY", "hint": "dashboard not built; see /api"})
else:  # pragma: no cover
    @app.get("/")
    async def index_fallback():
        return JSONResponse({"service": "QWENFINITY", "hint": "see /api and /docs"})
