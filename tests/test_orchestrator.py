"""Orchestrator: planning, multi-agent chaining, synthesis, human-approval passthrough."""

import pytest

from qwenfinity.orchestrator import orchestrator, AGENTS, PLAYBOOKS


@pytest.mark.asyncio
async def test_catalog_exposes_agents_and_playbooks():
    cat = orchestrator.catalog()
    assert {a["key"] for a in cat["agents"]} == set(AGENTS)
    assert len(cat["playbooks"]) >= 3


@pytest.mark.asyncio
async def test_plan_returns_ordered_valid_steps():
    plan = await orchestrator.plan("Should we renew the Globex vendor contract given their risk?")
    assert plan["steps"]
    assert all(s["agent"] in AGENTS for s in plan["steps"])
    assert len(plan["steps"]) <= 5


@pytest.mark.asyncio
async def test_run_vendor_risk_chains_memory_then_decision():
    r = await orchestrator.run("Review whether we should renew the contract with Globex Corp given their risk profile.")
    assert "cortex" in r["agents_used"]
    assert "senate" in r["agents_used"]
    assert r["synthesis"]
    # cortex must run before senate (recall grounds the decision)
    assert r["agents_used"].index("cortex") < r["agents_used"].index("senate")


@pytest.mark.asyncio
async def test_run_incident_surfaces_human_approval():
    r = await orchestrator.run("A checkout service alarm just fired. Investigate, decide a remediation and act on it.")
    assert "autopilot" in r["agents_used"]
    # The irreversible remediation must pause for a human, not auto-execute.
    assert len(r["pending_approvals"]) >= 1


@pytest.mark.asyncio
async def test_every_step_records_provider_and_timing():
    r = await orchestrator.run("Decide the message for our AI launch and produce a teaser video.")
    for s in r["steps"]:
        assert "provider" in s and "elapsed_ms" in s and s["status"]
