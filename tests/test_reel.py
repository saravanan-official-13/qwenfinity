"""Tests for the QWENFINITY Studio reel pipeline (AI Showrunner track).

Runs fully offline (forced mock, temp data dir). When ffmpeg is present it asserts
a real MP4 is produced; otherwise it asserts graceful degradation to frames +
voiceover + subtitles.
"""

from __future__ import annotations

import asyncio
from pathlib import Path

from PIL import Image

from qwenfinity.studio import ReelSpec, reel_studio
from qwenfinity.studio import subtitles as subs
from qwenfinity.studio.footage import burn_caption, dims_for, render_card
from qwenfinity.studio.render import renderer


# ------------------------------ subtitles ------------------------------ #
def test_segment_script_splits_on_sentences():
    segs = subs.segment_script("First idea here. Second idea follows! Third one?")
    assert len(segs) == 3
    assert segs[0].startswith("First")


def test_time_cues_sum_to_duration():
    segs = ["a short one", "a considerably longer caption than the first", "mid"]
    cues = subs.time_cues(segs, 9.0)
    assert len(cues) == 3
    assert abs(cues[-1].end - 9.0) < 0.01
    # weighting: the longest segment gets the most screen time
    durations = [c.duration for c in cues]
    assert durations[1] == max(durations)


def test_srt_and_ass_wellformed():
    cues = subs.time_cues(["hello world", "second line"], 4.0)
    srt = subs.build_srt(cues)
    assert "-->" in srt and srt.strip().startswith("1")
    ass = subs.build_ass(cues, 720, 1280)
    assert "[Script Info]" in ass and "Dialogue:" in ass and "PlayResY: 1280" in ass


# ------------------------------- footage ------------------------------- #
def test_render_card_produces_sized_png(tmp_path: Path):
    out = tmp_path / "card.png"
    render_card("A caption about focus", "focus", (720, 1280), 0, out)
    assert out.exists()
    with Image.open(out) as im:
        assert im.size == (720, 1280)


def test_burn_caption_modifies_frame(tmp_path: Path):
    out = tmp_path / "card.png"
    render_card("", "focus", (480, 854), 0, out)
    before = out.read_bytes()
    burn_caption(str(out), "This is the burned caption text", (480, 854))
    after = out.read_bytes()
    assert after != before
    with Image.open(out) as im:
        assert im.size == (480, 854)


def test_dims_for_aspects():
    assert dims_for("9:16")[1] > dims_for("9:16")[0]
    assert dims_for("16:9")[0] > dims_for("16:9")[1]
    assert dims_for("1:1")[0] == dims_for("1:1")[1]


# ---------------------------- end-to-end reel -------------------------- #
def test_reel_produces_media(tmp_path):
    spec = ReelSpec(
        topic="why consistency beats intensity",
        max_segments=3,
        budget_chars=350,
        aspect="9:16",
        fps=16,
        ken_burns=False,  # faster, deterministic for CI
    )
    m = asyncio.run(reel_studio.produce(spec))

    # structure
    assert m["id"].startswith("reel-")
    assert len(m["segments"]) >= 2
    assert len(m["assets"]) == len(m["segments"])
    stage_names = [s["stage"] for s in m["stages"]]
    assert stage_names == ["script", "voiceover", "subtitles", "footage", "render"]

    # ledger stays within the character budget
    assert m["ledger"]["within_char_budget"] is True

    # artifacts on disk
    base = reel_studio.media_path(m["id"], "subs.srt")
    assert base is not None and base.exists()
    assert reel_studio.media_path(m["id"], "voice.wav") is not None

    # path-traversal guard
    assert reel_studio.media_path(m["id"], "../manifest.json") is None
    assert reel_studio.media_path(m["id"], "/etc/passwd") is None

    # manifest round-trips
    assert reel_studio.get_manifest(m["id"])["id"] == m["id"]

    # real MP4 when ffmpeg is available; graceful manifest otherwise
    if renderer.available():
        assert m["video"]["file"] == "reel.mp4"
        mp4 = reel_studio.media_path(m["id"], "reel.mp4")
        assert mp4 is not None and mp4.stat().st_size > 1000
    else:
        assert m["video"]["file"] is None


def test_reel_accepts_user_script():
    spec = ReelSpec(
        topic="brand story",
        script="We started in a garage. We shipped every week. Today millions rely on us.",
        max_segments=3,
        aspect="1:1",
        fps=16,
        ken_burns=False,
    )
    m = asyncio.run(reel_studio.produce(spec))
    assert "garage" in m["script"]
    assert len(m["segments"]) >= 2
