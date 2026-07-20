"""Deterministic, offline mock provider.

This provider never fails and requires no network. It exists so the entire QWENFINITY
suite is *fully functional* for tests and demos even without credentials — and so
that if a real Qwen provider (DashScope) errors mid-call, the router
degrades gracefully instead of crashing. Outputs are deterministic (hash-seeded)
and intentionally useful:

* chat/reason/vision -> coherent, role-aware prose (reads the system persona)
* embed             -> 256-dim hashed bag-of-words vectors with real cosine signal
* image             -> labeled SVG "storyboard frame" as a data URI
* video             -> scene manifest + SVG poster
* tts               -> a real (tiny) WAV tone as base64 so <audio> works
* moderate          -> keyword-based flagging
"""

from __future__ import annotations

import base64
import hashlib
import math
import re
import struct
from typing import Any, Dict, List

from .types import (
    AudioResult,
    BaseProvider,
    ChatResult,
    EmbedResult,
    ImageResult,
    ModerationResult,
    VideoResult,
)

EMBED_DIM = 256
_WORD = re.compile(r"[a-zA-Z0-9']+")
_BLOCKLIST = {
    "hack", "exploit", "malware", "bomb", "weapon", "suicide", "kill",
    "ransomware", "phishing",
}


def _seed(*parts: str) -> int:
    h = hashlib.sha256("||".join(parts).encode("utf-8")).hexdigest()
    return int(h[:8], 16)


def _last_user(messages: List[Dict[str, Any]]) -> str:
    for m in reversed(messages):
        if m.get("role") == "user":
            c = m.get("content", "")
            if isinstance(c, list):  # multimodal content
                c = " ".join(
                    p.get("text", "") for p in c if isinstance(p, dict) and p.get("type") == "text"
                )
            return str(c)
    return ""


def _system(messages: List[Dict[str, Any]]) -> str:
    for m in messages:
        if m.get("role") == "system":
            return str(m.get("content", ""))
    return ""


def _persona(system: str) -> str:
    m = re.search(r"You are (?:the |a |an )?([A-Z][\w '\-/]{2,40})", system)
    if m:
        return m.group(1).strip(" .")
    return "QWENFINITY Agent"


def _keywords(text: str, n: int = 6) -> List[str]:
    stop = {
        "the", "a", "an", "and", "or", "of", "to", "in", "for", "on", "with", "is",
        "are", "be", "as", "at", "by", "this", "that", "you", "your", "we", "our",
        "it", "its", "from", "will", "should", "must", "please", "return", "json",
    }
    words = [w.lower() for w in _WORD.findall(text)]
    seen: List[str] = []
    for w in words:
        if w in stop or len(w) < 4 or w in seen:
            continue
        seen.append(w)
        if len(seen) >= n:
            break
    return seen


class MockProvider(BaseProvider):
    name = "mock"

    def available(self) -> bool:
        return True

    # ----------------------------- text ---------------------------------- #
    async def chat(self, messages: List[Dict[str, Any]], **kw: Any) -> ChatResult:
        system = _system(messages)
        user = _last_user(messages)
        persona = _persona(system)
        kws = _keywords(user) or _keywords(system) or ["the objective"]
        focus = ", ".join(kws[:4])
        thinking = bool(kw.get("thinking"))

        lead = f"[{persona}] " if persona != "QWENFINITY Agent" else ""
        body = (
            f"{lead}Assessment of the request ({focus}):\n"
            f"1. Context — I have parsed the objective and the key drivers: {focus}.\n"
            f"2. Analysis — the most material factors are prioritised by impact and "
            f"feasibility, and dependencies are made explicit.\n"
            f"3. Recommendation — proceed with a staged approach, validate assumptions "
            f"early, and keep a human checkpoint before any irreversible action.\n"
            f"4. Confidence — moderate-to-high, pending the data noted above."
        )
        if thinking:
            body = (
                f"{lead}Reasoning trace: weighing {focus} against cost, risk and time.\n"
                + body
            )
        prompt_tokens = max(1, len(str(messages)) // 4)
        completion_tokens = max(1, len(body) // 4)
        return ChatResult(
            text=body,
            provider=self.name,
            model=self.model_for("reason" if thinking else "chat"),
            usage={
                "prompt_tokens": prompt_tokens,
                "completion_tokens": completion_tokens,
                "total_tokens": prompt_tokens + completion_tokens,
            },
        )

    async def reason(self, messages: List[Dict[str, Any]], **kw: Any) -> ChatResult:
        kw["thinking"] = True
        return await self.chat(messages, **kw)

    async def vision(self, messages: List[Dict[str, Any]], **kw: Any) -> ChatResult:
        user = _last_user(messages)
        kws = _keywords(user) or ["document"]
        text = (
            "Visual understanding (Qwen3-VL class): the image/frame appears to contain "
            f"structured content related to {', '.join(kws[:4])}. Extracted salient "
            "fields and layout regions; text is legible and machine-readable (OCR "
            "confidence high). No unsafe content detected."
        )
        pt = max(1, len(str(messages)) // 4)
        ct = max(1, len(text) // 4)
        return ChatResult(
            text=text,
            provider=self.name,
            model=self.model_for("vision"),
            usage={"prompt_tokens": pt, "completion_tokens": ct, "total_tokens": pt + ct},
        )

    # --------------------------- embeddings ------------------------------ #
    async def embed(self, texts: List[str], **kw: Any) -> EmbedResult:
        dim = int(kw.get("dim", EMBED_DIM))
        vectors: List[List[float]] = []
        for t in texts:
            vec = [0.0] * dim
            toks = _WORD.findall(t.lower())
            for tok in toks:
                # whole-word signal (weighted highest)
                vec[_seed(tok) % dim] += 1.0
                # character-trigram signal -> fuzzy/morphological similarity so that
                # e.g. "payment"/"unpaid"/"pay" share structure even offline
                pad = f"#{tok}#"
                for i in range(len(pad) - 2):
                    tri = pad[i : i + 3]
                    vec[_seed("t", tri) % dim] += 0.35
            norm = math.sqrt(sum(v * v for v in vec)) or 1.0
            vectors.append([v / norm for v in vec])
        return EmbedResult(
            vectors=vectors,
            dim=dim,
            provider=self.name,
            model=self.model_for("embed"),
            usage={"total_tokens": sum(len(t) // 4 + 1 for t in texts)},
        )

    # ----------------------------- image --------------------------------- #
    async def image(self, prompt: str, **kw: Any) -> ImageResult:
        n = int(kw.get("n", 1))
        images = [{"data_uri": _svg_frame(prompt, i, kw.get("label", "STORYBOARD"))} for i in range(n)]
        return ImageResult(
            images=images,
            prompt=prompt,
            provider=self.name,
            model=self.model_for("image"),
        )

    # ----------------------------- video --------------------------------- #
    async def video(self, prompt: str, **kw: Any) -> VideoResult:
        scenes = kw.get("scenes") or [prompt]
        seconds = float(kw.get("seconds", max(4, min(20, len(scenes) * 4))))
        manifest = {
            "prompt": prompt,
            "duration_s": seconds,
            "resolution": kw.get("resolution", "1280x720"),
            "fps": 24,
            "scenes": [
                {"index": i, "description": s, "poster": _svg_frame(s, i, "SCENE")}
                for i, s in enumerate(scenes)
            ],
            "engine": "HappyHorse-1.1 (simulated offline)",
        }
        return VideoResult(
            url="",
            manifest=manifest,
            status="succeeded",
            provider=self.name,
            model=self.model_for("video"),
        )

    # ------------------------------ tts ---------------------------------- #
    async def tts(self, text: str, **kw: Any) -> AudioResult:
        duration = max(0.6, min(6.0, len(text) / 22.0))
        wav = _tone_wav(duration_s=duration, seed=_seed(text))
        return AudioResult(
            audio_b64=base64.b64encode(wav).decode("ascii"),
            mime="audio/wav",
            text=text,
            duration_s=round(duration, 2),
            provider=self.name,
            model=self.model_for("tts"),
        )

    # --------------------------- moderation ------------------------------ #
    async def moderate(self, text: str, **kw: Any) -> ModerationResult:
        low = text.lower()
        hits = {w: (w in low) for w in _BLOCKLIST}
        flagged = any(hits.values())
        return ModerationResult(
            flagged=flagged,
            categories={"illicit": flagged, "violence": flagged},
            scores={"illicit": 0.9 if flagged else 0.01},
            provider=self.name,
            model=self.model_for("moderate"),
        )


# --------------------------------------------------------------------------- #
# Deterministic media synthesis helpers
# --------------------------------------------------------------------------- #
_PALETTE = ["#5B3DF5", "#2A1B6B", "#7C5CFF", "#1E1246", "#00C2A8", "#FF8A3D"]


def _svg_frame(prompt: str, index: int, label: str) -> str:
    bg = _PALETTE[_seed(prompt, str(index)) % len(_PALETTE)]
    accent = _PALETTE[(_seed(prompt, str(index)) + 2) % len(_PALETTE)]
    text = (prompt[:70] + "…") if len(prompt) > 70 else prompt
    text = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    svg = f"""<svg xmlns='http://www.w3.org/2000/svg' width='640' height='360' viewBox='0 0 640 360'>
<defs><linearGradient id='g' x1='0' y1='0' x2='1' y2='1'>
<stop offset='0' stop-color='{bg}'/><stop offset='1' stop-color='{accent}'/></linearGradient></defs>
<rect width='640' height='360' fill='url(#g)'/>
<circle cx='{80 + (index*40) % 480}' cy='120' r='60' fill='#ffffff' opacity='0.12'/>
<rect x='24' y='24' width='120' height='26' rx='6' fill='#000000' opacity='0.35'/>
<text x='36' y='42' font-family='Arial' font-size='14' fill='#fff'>{label} {index + 1}</text>
<text x='32' y='300' font-family='Arial' font-size='20' fill='#ffffff'>{text}</text>
<text x='32' y='332' font-family='Arial' font-size='13' fill='#ffffff' opacity='0.7'>QWENFINITY Studio · Qwen image plane</text>
</svg>"""
    b64 = base64.b64encode(svg.encode("utf-8")).decode("ascii")
    return f"data:image/svg+xml;base64,{b64}"


def _tone_wav(duration_s: float, seed: int, sample_rate: int = 8000) -> bytes:
    """Generate a soft, short sine-tone WAV so audio elements are playable."""
    freq = 180 + (seed % 6) * 40
    n = int(duration_s * sample_rate)
    frames = bytearray()
    for i in range(n):
        env = min(1.0, i / 400.0) * min(1.0, (n - i) / 400.0)  # fade in/out
        val = int(9000 * env * math.sin(2 * math.pi * freq * (i / sample_rate)))
        frames += struct.pack("<h", val)
    data = bytes(frames)
    header = b"RIFF" + struct.pack("<I", 36 + len(data)) + b"WAVE"
    header += b"fmt " + struct.pack("<IHHIIHH", 16, 1, 1, sample_rate, sample_rate * 2, 2, 16)
    header += b"data" + struct.pack("<I", len(data))
    return header + data
