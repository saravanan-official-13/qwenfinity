"""Senate: consensus, transcript structure, and measurable baseline uplift."""

import pytest

from qwenfinity.senate import senate


@pytest.mark.asyncio
async def test_deliberation_produces_consensus_and_metrics():
    r = await senate.deliberate("Should we migrate billing to active-active?", rounds=1)
    assert r["consensus"].get("decision")
    m = r["metrics"]
    assert m["agents"] == 5
    assert m["rounds"] == 1
    assert "coverage_gain_x" in m
    assert m["baseline_considerations"] >= 0
    assert m["senate_considerations"] >= 0


@pytest.mark.asyncio
async def test_transcript_has_all_roles_each_round():
    r = await senate.deliberate("Adopt a four-day work week?", rounds=2)
    assert len(r["transcript"]) == 2
    for rnd in r["transcript"]:
        roles = {p["role"] for p in rnd["positions"]}
        assert {"Analyst", "Strategist", "Risk Officer", "Engineer", "Devil's Advocate"} <= roles


@pytest.mark.asyncio
async def test_decision_is_written_to_memory():
    from qwenfinity.cortex import cortex

    await senate.deliberate("Build vs buy an LLM gateway?", rounds=1, scope="org")
    decisions = [i for i in cortex.items.values() if i.kind == "decision"]
    assert decisions, "Senate should persist its decision to Cortex"


@pytest.mark.asyncio
async def test_negotiation_converges_and_reports_metrics():
    from qwenfinity.senate import negotiation, NEGOTIATION_PRESETS
    p = NEGOTIATION_PRESETS["sales_vs_finance"]
    r = await negotiation.negotiate(p["topic"], party_a=p["party_a"], party_b=p["party_b"], rounds=4)
    assert r["metrics"]["settled"] is True
    assert r["rounds_used"] <= r["max_rounds"]
    assert len(r["transcript"]) == r["rounds_used"]
    assert r["verdict"]["settlement"]
