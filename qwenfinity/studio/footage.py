"""Footage acquisition for QWENFINITY Studio reels.

Sources one visual asset per narration segment, in priority order:

  1. **Qwen image plane** — Wan / qwen-image text-to-image via the gateway
     (the default; maximizes Qwen service usage).
  2. **Stock providers** — Pexels / Pixabay photo search, when an API key is set.
  3. **Locally-rendered branded frame** — a deterministic Pillow gradient card
     with the caption, so a reel *always* renders even with no network at all.

Everything is normalized to a raster PNG at the reel's aspect ratio, ready for
the ffmpeg renderer.
"""

from __future__ import annotations

import base64
import hashlib
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from PIL import Image, ImageDraw, ImageFont

from ..config import settings
from ..gateway import gateway

ASPECTS: Dict[str, Tuple[int, int]] = {
    "9:16": (720, 1280),
    "16:9": (1280, 720),
    "1:1": (900, 900),
}

_PALETTE = [
    ("#5B3DF5", "#1E1246"),
    ("#00C2A8", "#063D3A"),
    ("#FF8A3D", "#5B2410"),
    ("#2A7BFF", "#0B1E4A"),
    ("#C64BFF", "#2A0B4A"),
    ("#FF4D6D", "#4A0B1E"),
]

_FONT_CANDIDATES = [
    "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
    "/System/Library/Fonts/Supplemental/Arial.ttf",
    "/System/Library/Fonts/Helvetica.ttc",
    "/Library/Fonts/Arial.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
]


@dataclass
class Asset:
    path: str
    keyword: str
    source: str            # "qwen-image" | "pexels" | "pixabay" | "rendered"
    provider: str = ""
    model: str = ""
    meta: Dict[str, Any] = field(default_factory=dict)

    def public(self) -> Dict[str, Any]:
        return {
            "keyword": self.keyword,
            "source": self.source,
            "provider": self.provider,
            "model": self.model,
            "file": Path(self.path).name,
        }


def dims_for(aspect: str) -> Tuple[int, int]:
    return ASPECTS.get(aspect, ASPECTS["9:16"])


def _seed(*parts: str) -> int:
    return int(hashlib.sha256("||".join(parts).encode("utf-8")).hexdigest()[:8], 16)


def _hex(c: str) -> Tuple[int, int, int]:
    c = c.lstrip("#")
    return tuple(int(c[i : i + 2], 16) for i in (0, 2, 4))  # type: ignore[return-value]


def _load_font(size: int) -> ImageFont.FreeTypeFont:
    for path in _FONT_CANDIDATES:
        try:
            return ImageFont.truetype(path, size)
        except Exception:
            continue
    return ImageFont.load_default()


def _wrap(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.ImageFont, max_w: int) -> List[str]:
    lines: List[str] = []
    line = ""
    for word in text.split():
        trial = f"{line} {word}".strip()
        if draw.textlength(trial, font=font) <= max_w or not line:
            line = trial
        else:
            lines.append(line)
            line = word
    if line:
        lines.append(line)
    return lines


def _gradient(size: Tuple[int, int], top: Tuple[int, int, int], bottom: Tuple[int, int, int]) -> Image.Image:
    w, h = size
    base = Image.new("RGB", size, top)
    grad = Image.new("L", (1, h))
    for y in range(h):
        grad.putpixel((0, y), int(255 * y / max(1, h - 1)))
    grad = grad.resize(size)
    bottom_img = Image.new("RGB", size, bottom)
    return Image.composite(bottom_img, base, grad)


def render_card(caption: str, keyword: str, size: Tuple[int, int], idx: int, out_path: Path) -> Path:
    """Render a deterministic branded frame with the caption (guaranteed path)."""
    w, h = size
    top, bottom = _PALETTE[_seed(keyword, str(idx)) % len(_PALETTE)]
    img = _gradient(size, _hex(top), _hex(bottom))
    draw = ImageDraw.Draw(img, "RGBA")

    # Soft vignette + accent orb for depth.
    orb_r = int(min(w, h) * 0.42)
    ox = int(w * (0.2 + 0.6 * ((_seed(keyword) % 100) / 100.0)))
    draw.ellipse([ox - orb_r, -orb_r, ox + orb_r, orb_r], fill=(255, 255, 255, 26))
    draw.rectangle([0, int(h * 0.55), w, h], fill=(0, 0, 0, 90))

    # Keyword label (kicker). The spoken caption is burned separately by
    # burn_caption so it renders identically over generated cards and real photos.
    kfont = _load_font(max(20, w // 26))
    draw.text((int(w * 0.06), int(h * 0.07)), f"◆ {keyword.upper()[:24]}", font=kfont, fill=(255, 255, 255, 235))

    bfont = _load_font(max(16, w // 40))
    draw.text((int(w * 0.06), int(h * 0.12)), "QWENFINITY Studio · Qwen media plane", font=bfont, fill=(255, 255, 255, 150))

    img.save(out_path, "PNG")
    return out_path


def burn_caption(path: str, caption: str, size: Tuple[int, int], *, position: str = "bottom") -> None:
    """Burn a styled subtitle band + wrapped caption onto a frame in place.

    Used instead of ffmpeg's ``subtitles`` filter, which requires a libass-enabled
    ffmpeg build that is not guaranteed to be present. This keeps caption burn-in
    fully portable and produces identical results over any footage source.
    """
    if not caption.strip():
        return
    w, h = size
    try:
        img = Image.open(path).convert("RGB")
    except Exception:
        return
    if img.size != size:
        img = _cover(img, size)
    draw = ImageDraw.Draw(img, "RGBA")
    font = _load_font(max(26, h // 24))
    margin = int(w * 0.07)
    lines = _wrap(draw, caption.strip()[:200], font, w - 2 * margin)[:4]
    line_h = int(font.size * 1.28)
    block_h = line_h * len(lines)
    band_top = h - int(h * 0.085) - block_h
    # Contrast band behind the text.
    draw.rectangle([0, band_top - int(line_h * 0.5), w, h], fill=(0, 0, 0, 120))
    y = band_top
    for ln in lines:
        tw = draw.textlength(ln, font=font)
        x = (w - tw) / 2
        # outline for readability, then fill
        for dx, dy in ((-2, 0), (2, 0), (0, -2), (0, 2)):
            draw.text((x + dx, y + dy), ln, font=font, fill=(20, 20, 20, 255))
        draw.text((x, y), ln, font=font, fill=(255, 255, 255, 255))
        y += line_h
    img.save(path, "PNG")


def _materialize_raster(image_dict: Dict[str, str], size: Tuple[int, int], out_path: Path) -> bool:
    """Turn a gateway image (url / b64 / raster data-uri) into a fitted PNG.

    Returns False for SVG/vector or any failure, so the caller can fall back.
    """
    try:
        raw: Optional[bytes] = None
        uri = image_dict.get("data_uri", "")
        if uri.startswith("data:image/svg"):
            return False
        if uri.startswith("data:image/"):
            raw = base64.b64decode(uri.split(",", 1)[1])
        elif image_dict.get("b64"):
            raw = base64.b64decode(image_dict["b64"])
        elif image_dict.get("url"):
            import httpx

            with httpx.Client(timeout=settings.request_timeout) as client:
                resp = client.get(image_dict["url"])
                resp.raise_for_status()
                raw = resp.content
        if not raw:
            return False
        import io

        src = Image.open(io.BytesIO(raw)).convert("RGB")
        fitted = _cover(src, size)
        fitted.save(out_path, "PNG")
        return True
    except Exception:
        return False


def _cover(img: Image.Image, size: Tuple[int, int]) -> Image.Image:
    """Scale + center-crop an image to exactly ``size`` (CSS object-fit: cover)."""
    tw, th = size
    sw, sh = img.size
    scale = max(tw / sw, th / sh)
    nw, nh = int(sw * scale), int(sh * scale)
    img = img.resize((nw, nh), Image.LANCZOS)
    left, top = (nw - tw) // 2, (nh - th) // 2
    return img.crop((left, top, left + tw, top + th))


async def _pexels_photo(keyword: str, size: Tuple[int, int], out_path: Path) -> bool:
    if not settings.pexels_api_key:
        return False
    try:
        import httpx

        async with httpx.AsyncClient(timeout=settings.request_timeout) as client:
            r = await client.get(
                "https://api.pexels.com/v1/search",
                params={"query": keyword, "per_page": 1, "orientation": "portrait"},
                headers={"Authorization": settings.pexels_api_key},
            )
            r.raise_for_status()
            photos = r.json().get("photos", [])
            if not photos:
                return False
            url = photos[0].get("src", {}).get("large2x") or photos[0].get("src", {}).get("large")
            if not url:
                return False
        return _materialize_raster({"url": url}, size, out_path)
    except Exception:
        return False


class FootageProvider:
    async def acquire(
        self,
        segments: List[str],
        keywords: List[str],
        *,
        aspect: str = "9:16",
        workdir: Path,
        source: str = "auto",
        module: str = "studio",
    ) -> List[Asset]:
        size = dims_for(aspect)
        workdir.mkdir(parents=True, exist_ok=True)
        assets: List[Asset] = []
        for i, seg in enumerate(segments):
            kw = keywords[i % len(keywords)] if keywords else _first_keyword(seg)
            out = workdir / f"frame_{i:03d}.png"
            asset: Optional[Asset] = None

            if source in ("auto", "stock") and settings.pexels_api_key:
                if await _pexels_photo(kw, size, out):
                    asset = Asset(str(out), kw, "pexels")

            if asset is None and source in ("auto", "generated", "qwen", "qwen-image"):
                try:
                    prompt = f"cinematic b-roll, {kw}, {seg[:70]}, high detail, no text"
                    img = await gateway.image(prompt, module=module, label="REEL", size=f"{size[0]}*{size[1]}")
                    if img.images and _materialize_raster(img.images[0], size, out):
                        asset = Asset(str(out), kw, "qwen-image", provider=img.provider, model=img.model)
                except Exception:
                    asset = None

            if asset is None:
                render_card(seg, kw, size, i, out)
                asset = Asset(str(out), kw, "rendered", provider="qwenfinity", model="pillow-card")

            assets.append(asset)
        return assets


def _first_keyword(text: str) -> str:
    words = [w for w in re.findall(r"[A-Za-z][A-Za-z0-9'-]{3,}", text)]
    return words[0].lower() if words else "story"


footage = FootageProvider()
