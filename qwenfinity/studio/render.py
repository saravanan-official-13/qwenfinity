"""ffmpeg-based reel renderer for QWENFINITY Studio.

Assembles per-segment frames (each held for its subtitle cue duration), an
optional slow Ken-Burns push, burned-in subtitles, the voiceover track, and an
optional ducked background-music bed into one vertical (or wide / square) MP4 —
in a single ffmpeg invocation. If ffmpeg is unavailable it raises
``RenderUnavailable`` so the orchestrator can return a render manifest instead of
crashing.
"""

from __future__ import annotations

import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional, Tuple

from ..config import settings


class RenderUnavailable(RuntimeError):
    """Raised when no ffmpeg binary is available to render."""


@dataclass
class RenderResult:
    path: str
    duration_s: float
    width: int
    height: int
    fps: int
    size_bytes: int
    command: str


class ReelRenderer:
    def __init__(self, ffmpeg_bin: Optional[str] = None) -> None:
        self.ffmpeg = ffmpeg_bin or settings.ffmpeg_bin or shutil.which("ffmpeg")

    def available(self) -> bool:
        return bool(self.ffmpeg)

    def render(
        self,
        *,
        frames: List[str],
        durations: List[float],
        audio_path: str,
        sub_path: Optional[str],
        out_path: Path,
        size: Tuple[int, int],
        fps: int = 24,
        bgm_path: Optional[str] = None,
        ken_burns: bool = True,
        bgm_volume: float = 0.16,
    ) -> RenderResult:
        if not self.available():
            raise RenderUnavailable("ffmpeg not found")
        if not frames:
            raise RenderUnavailable("no frames to render")

        w, h = size
        workdir = out_path.parent
        n = len(frames)
        durations = [max(0.4, float(d)) for d in durations][:n]
        while len(durations) < n:
            durations.append(1.5)

        cmd: List[str] = [self.ffmpeg, "-y"]
        for frame, dur in zip(frames, durations):
            cmd += ["-loop", "1", "-t", f"{dur:.3f}", "-i", frame]
        cmd += ["-i", audio_path]
        audio_idx = n
        if bgm_path:
            cmd += ["-stream_loop", "-1", "-i", bgm_path]
            bgm_idx = n + 1

        # Build the video filtergraph: normalize each still, optional Ken-Burns,
        # then concat all segments in order.
        parts: List[str] = []
        labels: List[str] = []
        for i, dur in enumerate(durations):
            total_frames = max(1, int(round(dur * fps)))
            if ken_burns:
                seg = (
                    f"[{i}:v]scale={w*2}:{h*2},"
                    f"zoompan=z='min(zoom+0.0009,1.14)':d={total_frames}:"
                    f"x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s={w}x{h}:fps={fps},"
                    f"setsar=1,format=yuv420p[v{i}]"
                )
            else:
                seg = f"[{i}:v]scale={w}:{h},setsar=1,fps={fps},format=yuv420p[v{i}]"
            parts.append(seg)
            labels.append(f"[v{i}]")
        parts.append(f"{''.join(labels)}concat=n={n}:v=1:a=0[cat]")

        # Subtitles are referenced by a plain relative name (cwd=workdir) to avoid
        # filtergraph path-escaping issues on arbitrary temp paths. Styling lives
        # inside the ASS file, so no fragile inline force_style is needed.
        sub_name = Path(sub_path).name if sub_path else ""
        if sub_name:
            parts.append(f"[cat]subtitles={sub_name}[vout]")
            vlabel = "[vout]"
        else:
            vlabel = "[cat]"

        maps: List[str] = ["-map", vlabel]
        if bgm_path:
            parts.append(
                f"[{audio_idx}:a]volume=1.0[a0];"
                f"[{bgm_idx}:a]volume={bgm_volume}[a1];"
                f"[a0][a1]amix=inputs=2:duration=first:dropout_transition=2[aout]"
            )
            maps += ["-map", "[aout]"]
        else:
            maps += ["-map", f"{audio_idx}:a"]

        cmd += ["-filter_complex", ";".join(parts)]
        cmd += maps
        cmd += [
            "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart",
            "-shortest", str(out_path),
        ]

        proc = subprocess.run(
            cmd, cwd=str(workdir), capture_output=True, text=True, timeout=settings.request_timeout * 6
        )
        if proc.returncode != 0 or not out_path.exists():
            # Retry once without Ken-Burns (zoompan is the most version-sensitive part).
            if ken_burns:
                return self.render(
                    frames=frames, durations=durations, audio_path=audio_path,
                    sub_path=sub_path, out_path=out_path, size=size, fps=fps,
                    bgm_path=bgm_path, ken_burns=False, bgm_volume=bgm_volume,
                )
            raise RenderUnavailable(f"ffmpeg failed: {proc.stderr[-400:]}")

        return RenderResult(
            path=str(out_path),
            duration_s=round(sum(durations), 2),
            width=w,
            height=h,
            fps=fps,
            size_bytes=out_path.stat().st_size,
            command=" ".join(cmd),
        )


renderer = ReelRenderer()
