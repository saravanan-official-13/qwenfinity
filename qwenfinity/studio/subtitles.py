"""Caption segmentation and SRT timing for QWENFINITY Studio reels.

Splits a narration script into caption-sized cues, then distributes the measured
voiceover duration across those cues weighted by their length (with a minimum
on-screen floor), and emits a standards-compliant SRT. This is what lets the
renderer burn perfectly-timed subtitles over the assembled footage.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import List

_SENTENCE = re.compile(r"[^.!?\n]+[.!?]?", re.UNICODE)


@dataclass
class Cue:
    index: int
    text: str
    start: float
    end: float

    @property
    def duration(self) -> float:
        return max(0.0, self.end - self.start)


def segment_script(script: str, *, max_chars: int = 90) -> List[str]:
    """Break a script into caption-sized chunks on sentence then word boundaries."""
    script = re.sub(r"\s+", " ", (script or "").strip())
    if not script:
        return []
    sentences = [s.strip() for s in _SENTENCE.findall(script) if s.strip()]
    if not sentences:
        sentences = [script]

    chunks: List[str] = []
    for sentence in sentences:
        if len(sentence) <= max_chars:
            chunks.append(sentence)
            continue
        # Long sentence: pack words into <= max_chars caption lines.
        line = ""
        for word in sentence.split(" "):
            if line and len(line) + 1 + len(word) > max_chars:
                chunks.append(line)
                line = word
            else:
                line = f"{line} {word}".strip()
        if line:
            chunks.append(line)
    return chunks


def _fmt_ts(seconds: float) -> str:
    seconds = max(0.0, seconds)
    ms = int(round(seconds * 1000.0))
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def time_cues(segments: List[str], total_duration: float, *, min_cue: float = 0.9) -> List[Cue]:
    """Distribute ``total_duration`` across ``segments`` weighted by char length."""
    segments = [s for s in segments if s.strip()]
    if not segments:
        return []
    total_duration = max(total_duration, min_cue * len(segments))
    weights = [max(1, len(s)) for s in segments]
    wsum = float(sum(weights))

    cues: List[Cue] = []
    t = 0.0
    for i, (seg, w) in enumerate(zip(segments, weights)):
        dur = max(min_cue, total_duration * (w / wsum))
        start, end = t, t + dur
        cues.append(Cue(index=i + 1, text=seg, start=start, end=end))
        t = end
    # Normalize so the last cue lands exactly on total_duration.
    scale = total_duration / t if t > 0 else 1.0
    scaled: List[Cue] = []
    acc = 0.0
    for c in cues:
        dur = c.duration * scale
        scaled.append(Cue(index=c.index, text=c.text, start=acc, end=acc + dur))
        acc += dur
    return scaled


def build_srt(cues: List[Cue]) -> str:
    """Render cues to SRT subtitle text."""
    blocks: List[str] = []
    for c in cues:
        blocks.append(f"{c.index}\n{_fmt_ts(c.start)} --> {_fmt_ts(c.end)}\n{c.text}")
    return "\n\n".join(blocks) + ("\n" if blocks else "")


def _fmt_ass_ts(seconds: float) -> str:
    seconds = max(0.0, seconds)
    cs = int(round(seconds * 100.0))
    h, cs = divmod(cs, 360_000)
    m, cs = divmod(cs, 6_000)
    s, cs = divmod(cs, 100)
    return f"{h:d}:{m:02d}:{s:02d}.{cs:02d}"


def _ass_escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace("{", "(").replace("}", ")").replace("\n", "\\N")


def build_ass(cues: List[Cue], width: int, height: int) -> str:
    """Render cues to a styled ASS file with the styling baked into the header.

    Burning ASS (vs inline ``force_style``) avoids ffmpeg filtergraph escaping
    issues and gives portable, high-contrast captions over any footage.
    """
    fontsize = max(24, height // 22)
    margin_v = max(48, height // 12)
    outline = max(2, height // 320)
    header = (
        "[Script Info]\n"
        "ScriptType: v4.00+\n"
        f"PlayResX: {width}\n"
        f"PlayResY: {height}\n"
        "WrapStyle: 2\n"
        "ScaledBorderAndShadow: yes\n\n"
        "[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, OutlineColour, BackColour, "
        "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, "
        "Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n"
        f"Style: Default,Arial,{fontsize},&H00FFFFFF,&H00202020,&H64000000,"
        f"-1,0,0,0,100,100,0,0,1,{outline},1,2,60,60,{margin_v},1\n\n"
        "[Events]\n"
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
    )
    events = [
        f"Dialogue: 0,{_fmt_ass_ts(c.start)},{_fmt_ass_ts(c.end)},Default,,0,0,0,,{_ass_escape(c.text)}"
        for c in cues
    ]
    return header + "\n".join(events) + ("\n" if events else "")


def script_to_srt(script: str, total_duration: float, *, max_chars: int = 90):
    """Convenience: script -> (cues, srt_text)."""
    cues = time_cues(segment_script(script, max_chars=max_chars), total_duration)
    return cues, build_srt(cues)
