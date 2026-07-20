"""Gateway result types, capability enum and provider base class."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

# Capabilities the gateway can route.
CAPABILITIES = (
    "chat",
    "reason",
    "vision",
    "embed",
    "image",
    "video",
    "tts",
    "omni",
    "moderate",
)


class GatewayError(Exception):
    """Base class for gateway errors."""


class CapabilityUnsupported(GatewayError):
    """Raised when a provider does not implement a capability."""


class ProviderUnavailable(GatewayError):
    """Raised when a provider cannot run (missing key/SDK/network)."""


@dataclass
class Result:
    """Common metadata attached to every gateway result."""

    provider: str = "mock"
    model: str = ""
    usage: Dict[str, int] = field(default_factory=dict)
    latency_ms: float = 0.0
    fallback: bool = False
    raw: Optional[Any] = None


@dataclass
class ChatResult(Result):
    text: str = ""

    def as_dict(self) -> Dict[str, Any]:
        return {
            "text": self.text,
            "provider": self.provider,
            "model": self.model,
            "usage": self.usage,
            "latency_ms": self.latency_ms,
            "fallback": self.fallback,
        }


@dataclass
class EmbedResult(Result):
    vectors: List[List[float]] = field(default_factory=list)
    dim: int = 0


@dataclass
class ImageResult(Result):
    # Each image is a dict with one of: {"data_uri": ...} | {"url": ...} | {"b64": ...}
    images: List[Dict[str, str]] = field(default_factory=list)
    prompt: str = ""

    def as_dict(self) -> Dict[str, Any]:
        return {
            "images": self.images,
            "prompt": self.prompt,
            "provider": self.provider,
            "model": self.model,
            "fallback": self.fallback,
        }


@dataclass
class VideoResult(Result):
    url: str = ""
    manifest: Dict[str, Any] = field(default_factory=dict)
    status: str = "succeeded"

    def as_dict(self) -> Dict[str, Any]:
        return {
            "url": self.url,
            "manifest": self.manifest,
            "status": self.status,
            "provider": self.provider,
            "model": self.model,
            "fallback": self.fallback,
        }


@dataclass
class AudioResult(Result):
    audio_b64: str = ""
    mime: str = "audio/wav"
    text: str = ""
    duration_s: float = 0.0

    def as_dict(self) -> Dict[str, Any]:
        return {
            "audio_b64": self.audio_b64,
            "mime": self.mime,
            "text": self.text,
            "duration_s": self.duration_s,
            "provider": self.provider,
            "model": self.model,
            "fallback": self.fallback,
        }


@dataclass
class ModerationResult(Result):
    flagged: bool = False
    categories: Dict[str, bool] = field(default_factory=dict)
    scores: Dict[str, float] = field(default_factory=dict)


class BaseProvider:
    """Provider interface. Subclasses implement the capabilities they support.

    Any unimplemented capability raises ``CapabilityUnsupported`` so the router
    can transparently fall through to the next configured provider.
    """

    name: str = "base"

    def available(self) -> bool:  # pragma: no cover - trivial
        return True

    def model_for(self, capability: str) -> str:
        from ..config import settings

        return settings.models.get(self.name, {}).get(capability, "")

    async def chat(self, messages: List[Dict[str, Any]], **kw: Any) -> ChatResult:
        raise CapabilityUnsupported(f"{self.name} has no chat")

    async def reason(self, messages: List[Dict[str, Any]], **kw: Any) -> ChatResult:
        # Default: reasoning is chat with a thinking hint; providers may override.
        return await self.chat(messages, **kw)

    async def vision(self, messages: List[Dict[str, Any]], **kw: Any) -> ChatResult:
        raise CapabilityUnsupported(f"{self.name} has no vision")

    async def embed(self, texts: List[str], **kw: Any) -> EmbedResult:
        raise CapabilityUnsupported(f"{self.name} has no embed")

    async def image(self, prompt: str, **kw: Any) -> ImageResult:
        raise CapabilityUnsupported(f"{self.name} has no image")

    async def video(self, prompt: str, **kw: Any) -> VideoResult:
        raise CapabilityUnsupported(f"{self.name} has no video")

    async def tts(self, text: str, **kw: Any) -> AudioResult:
        raise CapabilityUnsupported(f"{self.name} has no tts")

    async def moderate(self, text: str, **kw: Any) -> ModerationResult:
        raise CapabilityUnsupported(f"{self.name} has no moderate")
