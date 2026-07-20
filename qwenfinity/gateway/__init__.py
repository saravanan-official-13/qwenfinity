"""QWENFINITY Gateway package — one Qwen model plane, many providers."""

from .router import Gateway, gateway
from .types import (
    AudioResult,
    ChatResult,
    EmbedResult,
    ImageResult,
    ModerationResult,
    VideoResult,
)

__all__ = [
    "Gateway",
    "gateway",
    "ChatResult",
    "EmbedResult",
    "ImageResult",
    "VideoResult",
    "AudioResult",
    "ModerationResult",
]
