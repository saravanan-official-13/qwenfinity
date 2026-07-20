"""Studio: token-budget scene planning, full pipeline stages, budget ledger."""

import pytest

from qwenfinity.studio import studio
from qwenfinity.studio.studio import TokenBudget


def test_budget_planner_scales_scenes_with_budget():
    assert TokenBudget(total_tokens=12000).plan_scenes(6) >= TokenBudget(total_tokens=4000).plan_scenes(6)
    assert TokenBudget(total_tokens=1500).plan_scenes(6) >= 1  # always at least one


@pytest.mark.asyncio
async def test_full_pipeline_produces_all_stages():
    p = await studio.produce("An engineer saves an outage on day one", scenes=3, budget_tokens=9000)
    stages = {s["stage"] for s in p["stages"]}
    assert {"script", "storyboard", "video", "narration"} <= stages
    assert len(p["storyboard"]) == p["planned_scenes"]
    assert p["storyboard"][0]["image"]  # each frame has an image
    assert p["narration"]["audio_b64"]


@pytest.mark.asyncio
async def test_stays_within_budget_and_reports_ledger():
    p = await studio.produce("A city fixed by an AI", scenes=6, budget_tokens=8000)
    b = p["budget"]
    assert b["within_budget"] is True
    assert b["spent_total_token_equiv"] <= b["budget_tokens"]
    assert 0 <= b["utilization_pct"] <= 100


@pytest.mark.asyncio
async def test_low_budget_trims_scene_count():
    p = await studio.produce("test", scenes=6, budget_tokens=2000)
    assert p["planned_scenes"] < 6


@pytest.mark.asyncio
async def test_writers_room_precedes_script():
    p = await studio.produce("An engineer saves an outage", scenes=2, budget_tokens=9000, with_writers_room=True)
    room = p["writers_room"]
    roles = {c["role"] for c in room.get("contributors", [])}
    assert {"Showrunner", "Screenwriter", "Cinematographer"} <= roles
    assert p["stages"][0]["stage"] == "writers_room"
    assert room["treatment"].get("logline")
