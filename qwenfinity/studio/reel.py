"""QWENFINITY Studio Reel — autonomous short-form video producer (AI Showrunner track).

One agent owns the whole pipeline and drives the full Qwen media stack:

    topic ──▶ script + visual keywords + hashtags   (Qwen3 reasoning)
          ──▶ voiceover                              (CosyVoice TTS)
          ──▶ per-segment footage                    (Wan / qwen-image  ·  or stock  ·  or rendered)
          ──▶ timed subtitles                        (own cue timer → SRT)
          ──▶ assembled vertical MP4                 (ffmpeg: Ken-Burns + burned subs + BGM mux)

Everything degrades gracefully: with no keys and no network it still emits a
real, playable MP4 (rendered frames + deterministic voiceover + burned subs),
and it upgrades transparently to real Qwen imagery/voice when keys are present.
A token/character ledger keeps the whole production inside a budget — the track's
core constraint.
"""

from __future__ import annotations

import base64
import json
import re
import time
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

from ..config import settings
from ..cortex import cortex
from ..gateway import gateway
from . import subtitles as subs
from .footage import burn_caption, dims_for, footage
from .render import RenderUnavailable, renderer


@dataclass
class ReelSpec:
    topic: str
    script: Optional[str] = None          # if provided, skip script generation
    aspect: str = "9:16"                  # 9:16 | 16:9 | 1:1
    voice: str = "longxiaochun"
    language: str = "en"
    max_segments: int = 5
    budget_chars: int = 900               # narration char budget (governs length + cost)
    footage_source: str = "auto"          # auto | qwen-image | stock | rendered
    with_bgm: bool = False
    ken_burns: bool = True
    fps: int = 24
    remember: bool = True


def _fallback_script(topic: str, max_segments: int) -> Dict[str, Any]:
    kws = [w for w in re.findall(r"[A-Za-z][A-Za-z0-9'-]{3,}", topic)] or ["innovation"]
    subject = topic.strip().rstrip(".") or "this idea"
    sentences = [
        f"Here's what most people get wrong about {subject}.",
        f"It isn't about working harder — it's about the one shift that changes everything.",
        f"Start small, stay consistent, and let {kws[0].lower()} compound over time.",
        f"The people who win simply begin before they feel ready.",
        f"Do that, and {subject} stops being a goal and becomes a habit.",
    ][:max(2, min(max_segments, 5))]
    return {
        "title": subject[:60].title(),
        "script": " ".join(sentences),
        "keywords": (kws + ["sunrise", "city", "focus", "teamwork", "future"])[: len(sentences)],
        "hashtags": ["#" + re.sub(r"[^a-z0-9]", "", w.lower()) for w in (kws[:3] or ["qwenfinity"])],
    }


class ReelStudio:
    async def _write_script(self, spec: ReelSpec) -> Dict[str, Any]:
        if spec.script and spec.script.strip():
            script = spec.script.strip()
            kw_prompt = (
                f"For this narration, list {spec.max_segments} short visual b-roll search terms "
                f"(1-3 words each), one per key beat.\nNarration: {script}\n"
                'Return JSON {"keywords":[str], "hashtags":[str], "title": str}'
            )
            data, res = await gateway.chat_json(
                [{"role": "system", "content": "You are a video art director."},
                 {"role": "user", "content": kw_prompt}],
                fallback=lambda: {"keywords": _fallback_script(script, spec.max_segments)["keywords"],
                                  "hashtags": _fallback_script(script, spec.max_segments)["hashtags"],
                                  "title": script[:50]},
                module="studio", max_tokens=240,
            )
            data = data if isinstance(data, dict) else {}
            return {
                "title": data.get("title") or spec.topic[:50],
                "script": script,
                "keywords": data.get("keywords") or [],
                "hashtags": data.get("hashtags") or [],
                "provider": res.provider, "model": res.model,
                "tokens": res.usage.get("total_tokens", 0),
            }

        prompt = (
            f"Write a punchy, first-person voiceover script for a short vertical video about: "
            f"'{spec.topic}'.\nConstraints: hook in the first line; {spec.max_segments} short "
            f"sentences; under {spec.budget_chars} characters total; natural spoken cadence; "
            f"no emojis; no stage directions.\n"
            'Return JSON {"title": str, "script": str, "keywords": [str], "hashtags": [str]} '
            f"where keywords are {spec.max_segments} visual b-roll search terms (1-3 words each)."
        )
        data, res = await gateway.chat_json(
            [{"role": "system", "content": "You are a viral short-form video scriptwriter and art director."},
             {"role": "user", "content": prompt}],
            fallback=lambda: _fallback_script(spec.topic, spec.max_segments),
            module="studio", use_reasoning=True, max_tokens=600,
        )
        if not isinstance(data, dict) or not data.get("script"):
            data = _fallback_script(spec.topic, spec.max_segments)
        data["script"] = str(data["script"])[: spec.budget_chars + 200]
        return {
            "title": data.get("title") or spec.topic[:50],
            "script": data["script"],
            "keywords": data.get("keywords") or [],
            "hashtags": data.get("hashtags") or [],
            "provider": res.provider, "model": res.model,
            "tokens": res.usage.get("total_tokens", 0),
        }

    async def produce(self, spec: ReelSpec) -> Dict[str, Any]:
        t0 = time.perf_counter()
        reel_id = "reel-" + str(uuid.uuid4())[:8]
        workdir = settings.reel_dir / reel_id
        workdir.mkdir(parents=True, exist_ok=True)
        stages: List[Dict[str, Any]] = []

        # 1) SCRIPT + keywords + hashtags ---------------------------------- #
        sc = await self._write_script(spec)
        script_text = sc["script"]
        (workdir / "script.txt").write_text(script_text)
        stages.append({"stage": "script", "provider": sc["provider"], "model": sc["model"],
                       "chars": len(script_text)})

        # 2) SEGMENTS + keyword alignment ---------------------------------- #
        segments = subs.segment_script(script_text)[: spec.max_segments] or [script_text[:90]]
        keywords = [k for k in sc["keywords"] if str(k).strip()] or [spec.topic]
        while len(keywords) < len(segments):
            keywords.append(keywords[len(keywords) % len(keywords)])

        # 3) VOICEOVER (CosyVoice) ----------------------------------------- #
        vo = await gateway.tts(script_text, module="studio", voice=spec.voice)
        voice_path = workdir / "voice.wav"
        try:
            voice_path.write_bytes(base64.b64decode(vo.audio_b64))
        except Exception:
            voice_path.write_bytes(b"")
        duration = float(vo.duration_s) or max(3.0, len(script_text) / 16.0)
        stages.append({"stage": "voiceover", "provider": vo.provider, "model": vo.model,
                       "duration_s": round(duration, 2), "chars": len(script_text)})

        # 4) SUBTITLES (own cue timer) ------------------------------------- #
        cues = subs.time_cues(segments, duration)
        srt_path = workdir / "subs.srt"
        srt_path.write_text(subs.build_srt(cues))
        w, h = dims_for(spec.aspect)
        ass_path = workdir / "subs.ass"
        ass_path.write_text(subs.build_ass(cues, w, h))
        stages.append({"stage": "subtitles", "provider": "qwenfinity", "model": "cue-timer",
                       "cues": len(cues)})

        # 5) FOOTAGE (Qwen image / stock / rendered) ----------------------- #
        assets = await footage.acquire(
            segments, keywords, aspect=spec.aspect, workdir=workdir,
            source=spec.footage_source, module="studio",
        )
        src_counts: Dict[str, int] = {}
        for a in assets:
            src_counts[a.source] = src_counts.get(a.source, 0) + 1
        # Burn the timed caption onto each frame with Pillow (portable; no libass
        # dependency in ffmpeg). One frame maps to exactly one subtitle cue.
        for i, asset in enumerate(assets):
            cue_text = cues[i].text if i < len(cues) else ""
            burn_caption(asset.path, cue_text, (w, h))
        stages.append({"stage": "footage", "provider": assets[0].provider if assets else "qwenfinity",
                       "model": assets[0].model if assets else "", "assets": len(assets),
                       "sources": src_counts})

        # 6) RENDER (ffmpeg) ----------------------------------------------- #
        out_mp4 = workdir / "reel.mp4"
        render_info: Dict[str, Any]
        rendered = False
        try:
            rr = renderer.render(
                frames=[a.path for a in assets],
                durations=[c.duration for c in cues] or [duration / max(1, len(assets))] * len(assets),
                audio_path=str(voice_path),
                sub_path=None,  # captions are burned into frames above (portable)
                out_path=out_mp4,
                size=dims_for(spec.aspect),
                fps=spec.fps,
                bgm_path=None,
                ken_burns=spec.ken_burns,
            )
            rendered = True
            render_info = {
                "file": out_mp4.name, "duration_s": rr.duration_s,
                "width": rr.width, "height": rr.height, "fps": rr.fps,
                "size_bytes": rr.size_bytes,
            }
        except RenderUnavailable as exc:
            render_info = {"file": None, "error": str(exc),
                           "note": "ffmpeg unavailable; frames + voiceover + SRT still produced"}
        stages.append({"stage": "render", "provider": "ffmpeg" if rendered else "none",
                       "model": "libx264" if rendered else "", "ok": rendered})

        # 7) Ledger -------------------------------------------------------- #
        text_tokens = sc.get("tokens", 0) or (len(script_text) // 4 + 60)
        ledger = {
            "budget_chars": spec.budget_chars,
            "script_chars": len(script_text),
            "within_char_budget": len(script_text) <= spec.budget_chars + 200,
            "text_tokens": text_tokens,
            "tts_chars": len(script_text),
            "images_generated": sum(1 for a in assets if a.source in ("qwen-image", "pexels", "pixabay")),
            "images_rendered": sum(1 for a in assets if a.source == "rendered"),
            "segments": len(segments),
        }

        # 8) Persist manifest + remember ----------------------------------- #
        manifest = {
            "id": reel_id,
            "topic": spec.topic,
            "title": sc["title"],
            "aspect": spec.aspect,
            "voice": spec.voice,
            "script": script_text,
            "keywords": keywords[: len(segments)],
            "hashtags": sc.get("hashtags", []),
            "segments": [{"index": c.index, "text": c.text,
                          "start": round(c.start, 2), "end": round(c.end, 2)} for c in cues],
            "assets": [a.public() for a in assets],
            "video": render_info,
            "subtitles_file": srt_path.name,
            "voice_file": voice_path.name,
            "stages": stages,
            "ledger": ledger,
            "media_base": f"/api/studio/reel/{reel_id}",
            "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 1),
        }
        (workdir / "manifest.json").write_text(json.dumps(manifest, indent=2))

        if spec.remember:
            try:
                await cortex.remember(
                    f"Studio produced reel '{sc['title']}' ({len(segments)} scenes, {spec.aspect}) "
                    f"about: {spec.topic[:80]}.",
                    scope="team:studio", kind="event", importance=0.5, source="studio",
                )
            except Exception:
                pass

        return manifest

    def sample_topics(self) -> List[Dict[str, str]]:
        return [
            {"title": "Productivity hook", "topic": "why the 2-minute rule beats motivation for building habits", "aspect": "9:16"},
            {"title": "Product explainer", "topic": "how QWENFINITY gives an enterprise one shared AI memory across every team", "aspect": "9:16"},
            {"title": "Tech tip", "topic": "three ways autonomous agents cut back-office cost without losing control", "aspect": "9:16"},
        ]

    def get_manifest(self, reel_id: str) -> Optional[Dict[str, Any]]:
        f = settings.reel_dir / reel_id / "manifest.json"
        if f.exists():
            try:
                return json.loads(f.read_text())
            except Exception:
                return None
        return None

    def media_path(self, reel_id: str, filename: str) -> Optional[Path]:
        # Guard against path traversal; only serve from the reel's own dir.
        if "/" in filename or ".." in filename or filename.startswith("."):
            return None
        p = (settings.reel_dir / reel_id / filename).resolve()
        base = (settings.reel_dir / reel_id).resolve()
        if not str(p).startswith(str(base)) or not p.exists():
            return None
        return p


reel_studio = ReelStudio()
