"""Cortex: memory write/recall ranking, retention/forgetting, consolidation."""

import time

import pytest

from qwenfinity.cortex import cortex, retention
from qwenfinity.cortex.store import MemoryItem


@pytest.mark.asyncio
async def test_remember_and_recall_ranks_relevant_first():
    await cortex.remember("Globex invoices escalate to the Finance lead", scope="team:finance", importance=0.7)
    await cortex.remember("The team offsite is in Lisbon", scope="org", importance=0.3)
    hits = await cortex.recall("vendor invoice escalation", scopes=["team:finance", "org"], top_k=2)
    assert hits
    assert "Globex" in hits[0][0].text


@pytest.mark.asyncio
async def test_scope_filtering():
    await cortex.remember("finance-only secret", scope="team:finance", importance=0.5)
    hits = await cortex.recall("secret", scopes=["team:hr"], top_k=5)
    assert all(h[0].scope == "team:hr" for h in hits)  # no finance leakage


def test_retention_decays_with_age_but_protects_importance():
    now = time.time()
    fresh = MemoryItem("1", "x", "org", "fact", 0.5, "t", now, now)
    old = MemoryItem("2", "x", "org", "fact", 0.5, "t", now - 60 * 24 * 3600, now - 60 * 24 * 3600)
    pinned = MemoryItem("3", "x", "org", "fact", 0.95, "t", now - 60 * 24 * 3600, now - 60 * 24 * 3600)
    assert retention(fresh, now) > retention(old, now)
    assert retention(pinned, now) > retention(old, now)


@pytest.mark.asyncio
async def test_forgetting_prunes_low_value_and_keeps_pinned():
    await cortex.remember("ephemeral trivia about nothing", scope="org", kind="event", importance=0.1)
    await cortex.remember("critical compliance rule", scope="org", kind="fact", importance=0.95)
    res = cortex.forget(horizon_hours=24 * 365, dry_run=False)
    assert res["forgotten_count"] >= 1
    remaining = [i.text for i in cortex.items.values()]
    assert any("critical compliance" in t for t in remaining)


@pytest.mark.asyncio
async def test_stats_shape():
    await cortex.remember("a", scope="org", importance=0.5)
    s = cortex.stats()
    assert s["total"] == 1 and "by_scope" in s and "avg_retention" in s


@pytest.mark.asyncio
async def test_supersede_retires_outdated_memory():
    await cortex.remember("Acme payment terms are net-30", scope="team:finance", importance=0.6)
    await cortex.remember("Acme payment terms are net-45", scope="team:finance", importance=0.6)
    contra = cortex.contradictions()
    assert contra, "changed term should create a superseded pair"
    hits = await cortex.recall("Acme payment terms", scopes=["team:finance"], top_k=5)
    texts = " ".join(h[0].text for h in hits)
    assert "net-45" in texts and "net-30" not in texts  # only the current fact is recalled


@pytest.mark.asyncio
async def test_recall_budgeted_respects_token_cap():
    for t in ["Refund policy is 30 days", "SLA is 99.9 percent", "Contracts need SOC2 evidence",
              "Renewal notice is 60 days", "Support tier is gold", "Data stays in region"]:
        await cortex.remember(t, scope="org", importance=0.5)
    b = await cortex.recall_budgeted("policies and terms", token_budget=40, scopes=["org"])
    assert b["tokens_used"] <= b["token_budget"]
    assert b["selected_count"] >= 1
    assert b["considered_count"] >= b["selected_count"]
