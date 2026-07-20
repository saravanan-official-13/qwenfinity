"""Produce a single QWENFINITY Studio reel from the command line.

Usage:
    ./.venv/bin/python scripts/make_reel.py "your topic here" [--aspect 9:16] [--segments 4]
    QWENFINITY_FORCE_MOCK=1 ./.venv/bin/python scripts/make_reel.py "offline demo topic"

Prints the manifest summary and the path to the assembled MP4.
"""

from __future__ import annotations

import argparse
import asyncio
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from qwenfinity.config import settings  # noqa: E402
from qwenfinity.studio import ReelSpec, reel_studio  # noqa: E402


async def main() -> None:
    ap = argparse.ArgumentParser(description="Produce an QWENFINITY Studio reel.")
    ap.add_argument("topic", nargs="?", default="why small daily habits beat motivation")
    ap.add_argument("--aspect", default="9:16", choices=["9:16", "16:9", "1:1"])
    ap.add_argument("--segments", type=int, default=4)
    ap.add_argument("--source", default="auto", choices=["auto", "qwen-image", "stock", "rendered"])
    ap.add_argument("--script", default=None, help="use your own script instead of generating one")
    args = ap.parse_args()

    print(f"Producing reel · topic={args.topic!r} · aspect={args.aspect} · segments={args.segments}")
    print(f"ffmpeg available: {settings.ffmpeg_available}\n")

    m = await reel_studio.produce(ReelSpec(
        topic=args.topic, script=args.script, aspect=args.aspect,
        max_segments=args.segments, footage_source=args.source,
    ))

    print(f"  title      : {m['title']}")
    print(f"  script     : {m['script'][:120]}…")
    print(f"  keywords   : {m['keywords']}")
    print(f"  segments   : {len(m['segments'])}")
    for s in m["stages"]:
        extra = s.get("sources") or s.get("assets") or s.get("cues") or ""
        print(f"    - {s['stage']:<10} {s.get('provider','')}/{s.get('model','')} {extra}")
    v = m["video"]
    if v.get("file"):
        path = settings.reel_dir / m["id"] / v["file"]
        print(f"\n  ✅ MP4: {path}  ({v['width']}x{v['height']}, {v['duration_s']}s, {v['size_bytes']//1024} KB)")
    else:
        print(f"\n  ⚠️  No MP4 ({v.get('note','')}). Frames/voice/subs are in {settings.reel_dir / m['id']}")


if __name__ == "__main__":
    asyncio.run(main())
