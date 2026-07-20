"""Central configuration for QWENFINITY.

All secrets are loaded from the environment (never hard-coded). The project `.env`
lives one directory up from this package and is loaded automatically.
"""

from __future__ import annotations

import os
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional

try:  # dotenv is optional at runtime but present in requirements
    from dotenv import load_dotenv

    # Load the project .env (…/Project/.env) then any local .env.
    _PROJECT_ROOT = Path(__file__).resolve().parent.parent
    load_dotenv(_PROJECT_ROOT / ".env")
    load_dotenv()  # also pick up CWD .env if present (does not override)
except Exception:  # pragma: no cover - dotenv always available in practice
    _PROJECT_ROOT = Path(__file__).resolve().parent.parent


# --------------------------------------------------------------------------- #
# Base URLs (Alibaba DashScope — International / Singapore region)
# --------------------------------------------------------------------------- #
DASHSCOPE_OPENAI_BASE_URL = os.getenv(
    "DASHSCOPE_OPENAI_BASE_URL",
    "https://dashscope-intl.aliyuncs.com/compatible-mode/v1",
)
DASHSCOPE_ANTHROPIC_BASE_URL = os.getenv(
    "DASHSCOPE_ANTHROPIC_BASE_URL",
    "https://dashscope-intl.aliyuncs.com/apps/anthropic",
)
DASHSCOPE_NATIVE_BASE_URL = os.getenv(
    "DASHSCOPE_NATIVE_BASE_URL",
    "https://dashscope-intl.aliyuncs.com/api/v1",
)


# --------------------------------------------------------------------------- #
# Credentials
# --------------------------------------------------------------------------- #
DASHSCOPE_API_KEY = os.getenv("DASHSCOPE_API_KEY", "") or os.getenv("API_KEY", "")

# Optional stock-footage providers for QWENFINITY Studio reels. When absent, Studio
# sources visuals from the Qwen image/video plane (Wan / HappyHorse) and falls
# back to locally-rendered branded frames, so reels always render.
PEXELS_API_KEY = os.getenv("PEXELS_API_KEY", "")
PIXABAY_API_KEY = os.getenv("PIXABAY_API_KEY", "")


def _env(name: str, default: str) -> str:
    val = os.getenv(name, "")
    return val if val else default


# --------------------------------------------------------------------------- #
# Model registry: logical capability -> concrete model id, per provider.
# QWENFINITY runs entirely on Qwen Cloud (Alibaba Cloud DashScope), reached through
# the OpenAI- and Anthropic-compatible endpoints plus native DashScope REST.
# --------------------------------------------------------------------------- #
MODELS: Dict[str, Dict[str, str]] = {
    "dashscope_openai": {
        "chat": _env("DASHSCOPE_CHAT_MODEL", "qwen-plus"),
        "reason": _env("DASHSCOPE_REASON_MODEL", "qwen-plus"),
        "vision": _env("DASHSCOPE_VISION_MODEL", "qwen-vl-plus"),
        "embed": _env("DASHSCOPE_EMBED_MODEL", "text-embedding-v3"),
        "image": _env("DASHSCOPE_IMAGE_MODEL", "wan2.6-t2i"),
        "video": _env("DASHSCOPE_VIDEO_MODEL", "happyhorse-1.1-t2v"),
        "tts": _env("DASHSCOPE_TTS_MODEL", "cosyvoice-v3-plus"),
        "omni": _env("DASHSCOPE_OMNI_MODEL", "qwen3-omni-flash"),
        "moderate": _env("DASHSCOPE_MODERATE_MODEL", "qwen-plus"),
    },
    "dashscope_anthropic": {
        "chat": _env("DASHSCOPE_ANTHROPIC_MODEL", "qwen3-max"),
        "reason": _env("DASHSCOPE_ANTHROPIC_MODEL", "qwen3-max"),
        "vision": _env("DASHSCOPE_ANTHROPIC_VISION_MODEL", "qwen-vl-max"),
    },
    "mock": {
        "chat": "qwenfinity-mock/qwen3-32b",
        "reason": "qwenfinity-mock/qwen3-32b-thinking",
        "vision": "qwenfinity-mock/qwen3-vl-32b",
        "embed": "qwenfinity-mock/qwen3-embedding-0.6b",
        "image": "qwenfinity-mock/wan2.6-t2i",
        "video": "qwenfinity-mock/happyhorse-1.1-t2v",
        "tts": "qwenfinity-mock/cosyvoice-v3-plus",
        "omni": "qwenfinity-mock/qwen3-omni-flash",
        "moderate": "qwenfinity-mock/moderation",
    },
}


def _order(cap: str, default: List[str]) -> List[str]:
    raw = os.getenv(f"QWENFINITY_ORDER_{cap.upper()}", "")
    if raw:
        return [p.strip() for p in raw.split(",") if p.strip()]
    return default


# Per-capability provider preference. Text/vision default to the DashScope
# OpenAI-compatible plane, then the Anthropic-compatible plane, then the
# deterministic mock so the suite is always fully functional. Media generation
# uses DashScope, which hosts Wan / HappyHorse / CosyVoice / Qwen3-Omni.
PROVIDER_ORDER: Dict[str, List[str]] = {
    "chat": _order("chat", ["dashscope_openai", "dashscope_anthropic", "mock"]),
    "reason": _order("reason", ["dashscope_anthropic", "dashscope_openai", "mock"]),
    "vision": _order("vision", ["dashscope_openai", "mock"]),
    # Embeddings power the Cortex memory fabric and are called on every remember/
    # recall, so they must be reliable and dimension-consistent. DashScope
    # text-embedding-v3 (canonical 512-dim) leads, with the deterministic mock as
    # the always-on fallback.
    "embed": _order("embed", ["dashscope_openai", "mock"]),
    "image": _order("image", ["dashscope_openai", "mock"]),
    "video": _order("video", ["dashscope_openai", "mock"]),
    "tts": _order("tts", ["dashscope_openai", "mock"]),
    "omni": _order("omni", ["dashscope_openai", "mock"]),
    "moderate": _order("moderate", ["dashscope_openai", "mock"]),
}


@dataclass
class Settings:
    """Runtime settings snapshot used across the app."""

    dashscope_api_key: str = DASHSCOPE_API_KEY
    dashscope_openai_base_url: str = DASHSCOPE_OPENAI_BASE_URL
    dashscope_anthropic_base_url: str = DASHSCOPE_ANTHROPIC_BASE_URL
    dashscope_native_base_url: str = DASHSCOPE_NATIVE_BASE_URL
    data_dir: Path = field(default_factory=lambda: Path(os.getenv("QWENFINITY_DATA_DIR", str(_PROJECT_ROOT / "data"))))
    request_timeout: float = float(os.getenv("QWENFINITY_REQUEST_TIMEOUT", "45"))
    # Canonical embedding dimension enforced across every provider so the Cortex
    # vector store never sees mixed dimensions (DashScope text-embedding-v3
    # supports 512; the offline embedder and any other provider are resized to it).
    embed_dim: int = int(os.getenv("QWENFINITY_EMBED_DIM", "512"))
    # Force offline determinism (skip network providers entirely) for demos/tests.
    force_mock: bool = os.getenv("QWENFINITY_FORCE_MOCK", "").lower() in {"1", "true", "yes"}
    models: Dict[str, Dict[str, str]] = field(default_factory=lambda: MODELS)
    provider_order: Dict[str, List[str]] = field(default_factory=lambda: PROVIDER_ORDER)

    # --- QWENFINITY Studio reel pipeline (AI Showrunner track) --- #
    pexels_api_key: str = PEXELS_API_KEY
    pixabay_api_key: str = PIXABAY_API_KEY
    ffmpeg_bin: Optional[str] = field(
        default_factory=lambda: os.getenv("QWENFINITY_FFMPEG_BIN") or shutil.which("ffmpeg")
    )

    def __post_init__(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)

    @property
    def reel_dir(self) -> Path:
        d = self.data_dir / "reels"
        d.mkdir(parents=True, exist_ok=True)
        return d

    @property
    def ffmpeg_available(self) -> bool:
        return bool(self.ffmpeg_bin)

    @property
    def dashscope_enabled(self) -> bool:
        return bool(self.dashscope_api_key) and not self.force_mock

    def masked(self) -> Dict[str, object]:
        """Config snapshot safe to expose to the dashboard (keys masked)."""

        def mask(k: str) -> str:
            if not k:
                return ""
            return f"{k[:4]}…{k[-4:]}" if len(k) > 10 else "set"

        return {
            "dashscope_api_key": mask(self.dashscope_api_key),
            "dashscope_openai_base_url": self.dashscope_openai_base_url,
            "dashscope_anthropic_base_url": self.dashscope_anthropic_base_url,
            "dashscope_enabled": self.dashscope_enabled,
            "force_mock": self.force_mock,
            "models": self.models,
            "provider_order": self.provider_order,
            "studio": {
                "ffmpeg_available": self.ffmpeg_available,
                "stock_footage": {
                    "pexels": bool(self.pexels_api_key),
                    "pixabay": bool(self.pixabay_api_key),
                },
            },
        }


settings = Settings()
