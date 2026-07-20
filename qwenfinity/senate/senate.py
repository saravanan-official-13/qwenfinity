"""QWENFINITY Senate — the multi-agent decision body (Agent Society track).

A society of specialist Qwen agents (Analyst, Strategist, Risk Officer, Engineer,
Devil's Advocate) that:
  1. open with independent positions,
  2. negotiate across rounds (seeing and rebutting each other),
  3. are synthesized by a Facilitator into a consensus decision + confidence,
  4. are benchmarked against a single-agent baseline to *measure* the uplift
     (coverage of considerations, confidence, tokens) — the track's core ask.

Decisions are written back to Cortex so the enterprise remembers why it decided.
"""

from __future__ import annotations

import asyncio
import re
import time
from typing import Any, Dict, List, Optional

from ..cortex import cortex
from ..gateway import gateway

ROLES: Dict[str, Dict[str, str]] = {
    "Analyst": {
        "lens": "evidence, data and quantitative impact",
        "system": "You are the Analyst. Ground every claim in data and quantify impact. Be precise and unemotional.",
    },
    "Strategist": {
        "lens": "options, long-term positioning and second-order effects",
        "system": "You are the Strategist. Frame the decision as options with long-term and second-order consequences.",
    },
    "Risk Officer": {
        "lens": "risk, compliance, security and failure modes",
        "system": "You are the Risk Officer. Surface risks, compliance issues, security exposure and failure modes. Be conservative.",
    },
    "Engineer": {
        "lens": "feasibility, implementation cost and delivery time",
        "system": "You are the Principal Engineer. Judge feasibility, implementation cost, delivery time and technical debt.",
    },
    "Devil's Advocate": {
        "lens": "challenging assumptions and steel-manning the opposite",
        "system": "You are the Devil's Advocate. Challenge the prevailing view and steel-man the opposite case.",
    },
}
DEFAULT_ROLES = ["Analyst", "Strategist", "Risk Officer", "Engineer", "Devil's Advocate"]


def _keywords(text: str, n: int = 5) -> List[str]:
    stop = {"the", "a", "an", "and", "or", "to", "of", "should", "we", "our", "for", "with", "is", "are", "in", "on"}
    words = [w.lower() for w in re.findall(r"[a-zA-Z][a-zA-Z0-9'-]{3,}", text)]
    out: List[str] = []
    for w in words:
        if w not in stop and w not in out:
            out.append(w)
        if len(out) >= n:
            break
    return out or ["the proposal"]


def _fallback_position(role: str, topic: str) -> Dict[str, Any]:
    kws = _keywords(topic)
    lens = ROLES.get(role, {}).get("lens", "the decision")
    return {
        "position": f"From the perspective of {lens}, {role} advises a staged, evidence-led approach to '{topic[:80]}'.",
        "key_points": [
            f"Prioritise {kws[0]} before {kws[-1]}.",
            f"Make {lens.split(',')[0]} explicit and measurable.",
            f"Define a reversible first step for {kws[0]}.",
        ],
        "concerns": [
            f"Unquantified assumptions around {kws[min(1, len(kws)-1)]}.",
            f"Hidden dependencies affecting {kws[-1]}.",
        ],
    }


def _fallback_consensus(topic: str, positions: Dict[str, Any]) -> Dict[str, Any]:
    kws = _keywords(topic)
    concerns: List[str] = []
    for p in positions.values():
        concerns.extend(p.get("concerns", []))
    return {
        "decision": f"Proceed with a staged rollout for '{topic[:80]}', starting with a reversible pilot on {kws[0]}, with a risk gate before scale-up.",
        "rationale": "Balances the Analyst's impact case and the Strategist's positioning against the Risk Officer's exposure, within the Engineer's feasibility envelope.",
        "tradeoffs": [f"Speed vs assurance on {kws[0]}", f"Cost now vs option value on {kws[-1]}"],
        "dissent": concerns[:3],
        "confidence": 0.72,
        "action_items": [
            f"Define success metrics for {kws[0]} pilot",
            "Set a risk gate and human checkpoint before scale-up",
            "Schedule a review after the pilot",
        ],
    }


class Senate:
    async def _position(self, role: str, topic: str, context: str, others: str) -> Dict[str, Any]:
        spec = ROLES[role]
        user = f"Decision topic: {topic}\n"
        if context:
            user += f"\nRelevant context/memory:\n{context}\n"
        if others:
            user += f"\nOther members have argued:\n{others}\n\nRebut or refine your stance accordingly."
        user += (
            "\nReturn JSON: {\"position\": str, \"key_points\": [str,str,str], \"concerns\": [str,str]}"
        )
        data, res = await gateway.chat_json(
            [{"role": "system", "content": spec["system"]}, {"role": "user", "content": user}],
            fallback=lambda: _fallback_position(role, topic),
            module="senate",
            use_reasoning=True,
            max_tokens=420,
        )
        if not isinstance(data, dict):
            data = _fallback_position(role, topic)
        data.setdefault("key_points", [])
        data.setdefault("concerns", [])
        return {"role": role, "provider": res.provider, "model": res.model, "tokens": res.usage.get("total_tokens", 0), **data}

    async def deliberate(
        self,
        topic: str,
        *,
        context: str = "",
        rounds: int = 2,
        roles: Optional[List[str]] = None,
        ground_with_memory: bool = True,
        scope: str = "org",
    ) -> Dict[str, Any]:
        t0 = time.perf_counter()
        roles = roles or DEFAULT_ROLES
        rounds = max(1, min(4, rounds))

        # 1. Ground the debate in organizational memory (Cortex).
        memory_context = context
        recalled: List[Dict[str, Any]] = []
        if ground_with_memory:
            hits = await cortex.recall(topic, scopes=[scope, "org"], top_k=4)
            recalled = [{"text": it.text, "kind": it.kind, "score": round(sc, 3)} for it, sc, _ in hits]
            if recalled:
                memory_context = (context + "\n" + "\n".join(f"- {h['text']}" for h in recalled)).strip()

        transcript: List[Dict[str, Any]] = []
        latest: Dict[str, Dict[str, Any]] = {}
        senate_tokens = 0
        for rnd in range(rounds):
            others_blob = ""
            if latest:
                others_blob = "\n".join(
                    f"{r}: {p['position']}" for r, p in latest.items()
                )
            results = await asyncio.gather(
                *[self._position(role, topic, memory_context, others_blob if rnd > 0 else "") for role in roles]
            )
            for p in results:
                latest[p["role"]] = p
                senate_tokens += p.get("tokens", 0)
            transcript.append({"round": rnd + 1, "positions": results})

        # 2. Facilitator synthesizes consensus.
        positions_blob = "\n".join(
            f"{r}: position={p['position']} | key_points={p.get('key_points')} | concerns={p.get('concerns')}"
            for r, p in latest.items()
        )
        facilitator_user = (
            f"Decision topic: {topic}\n\nMember positions after {rounds} round(s):\n{positions_blob}\n\n"
            "As the Facilitator, resolve conflicts and produce a negotiated consensus. Return JSON: "
            "{\"decision\": str, \"rationale\": str, \"tradeoffs\": [str], \"dissent\": [str], "
            "\"confidence\": number, \"action_items\": [str]}"
        )
        consensus, cres = await gateway.chat_json(
            [
                {"role": "system", "content": "You are the Facilitator/Chair of the Senate. Decide fairly and decisively."},
                {"role": "user", "content": facilitator_user},
            ],
            fallback=lambda: _fallback_consensus(topic, latest),
            module="senate",
            use_reasoning=True,
            max_tokens=600,
        )
        if not isinstance(consensus, dict):
            consensus = _fallback_consensus(topic, latest)
        senate_tokens += cres.usage.get("total_tokens", 0)

        # 3. Single-agent baseline for a measurable comparison.
        baseline_res = await gateway.chat_text(
            f"Make a decision on: {topic}. Give your recommendation and list the considerations.",
            system="You are a single generalist decision-making assistant.",
            module="senate",
            max_tokens=500,
        )
        baseline_tokens = baseline_res.usage.get("total_tokens", 0)

        # 4. Efficiency metrics.
        senate_considerations = set()
        for p in latest.values():
            for kp in p.get("key_points", []) + p.get("concerns", []):
                senate_considerations.add(re.sub(r"\s+", " ", str(kp).lower())[:60])
        baseline_considerations = set(
            re.sub(r"\s+", " ", ln.strip().lower())[:60]
            for ln in re.split(r"[\n\-•]+", baseline_res.text)
            if len(ln.strip()) > 12
        )
        metrics = {
            "senate_considerations": len(senate_considerations),
            "baseline_considerations": len(baseline_considerations),
            "coverage_gain_x": round(len(senate_considerations) / max(1, len(baseline_considerations)), 2),
            "senate_tokens": senate_tokens,
            "baseline_tokens": baseline_tokens,
            "confidence": consensus.get("confidence", 0.7),
            "considerations_per_1k_tokens": round(len(senate_considerations) / max(1, senate_tokens / 1000.0), 2),
            "rounds": rounds,
            "agents": len(roles),
        }

        # 5. Remember the decision.
        try:
            await cortex.remember(
                f"DECISION on '{topic}': {consensus.get('decision','')}",
                scope=scope,
                kind="decision",
                importance=0.85,
                source="senate",
                metadata={"confidence": consensus.get("confidence"), "action_items": consensus.get("action_items", [])},
            )
        except Exception:
            pass

        return {
            "topic": topic,
            "roles": roles,
            "rounds": rounds,
            "memory_grounding": recalled,
            "transcript": transcript,
            "consensus": consensus,
            "baseline": {"text": baseline_res.text, "provider": baseline_res.provider, "model": baseline_res.model},
            "metrics": metrics,
            "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 1),
        }


senate = Senate()


# --------------------------------------------------------------------------- #
# Negotiation mode (Agent Society: "resolve disagreements and execution conflicts")
# --------------------------------------------------------------------------- #
NEGOTIATION_PRESETS: Dict[str, Dict[str, Any]] = {
    "sales_vs_finance": {
        "topic": "What discount to offer TechNova on a 250-seat enterprise deal.",
        "party_a": {"name": "Sales", "objective": "maximize close probability; wants a deeper discount to win the deal"},
        "party_b": {"name": "Finance", "objective": "protect gross margin; wants the smallest discount that still closes"},
    },
    "buyer_vs_seller": {
        "topic": "Unit price for a 12-month supply contract of 10,000 components.",
        "party_a": {"name": "Buyer", "objective": "minimize unit price and secure flexible terms"},
        "party_b": {"name": "Seller", "objective": "maximize price and lock a long commitment"},
    },
    "eng_vs_product": {
        "topic": "Scope vs timeline for the Q3 platform release.",
        "party_a": {"name": "Product", "objective": "ship the full feature set on the original date"},
        "party_b": {"name": "Engineering", "objective": "protect quality; cut scope or move the date"},
    },
}


def _fallback_offer(party: Dict[str, str], round_idx: int, opponent_offer: str) -> Dict[str, Any]:
    # Concession rises with rounds so the deterministic path also converges.
    concede = min(100, 30 + round_idx * 22)
    name = party.get("name", "Party")
    return {
        "offer": f"{name} proposes a mid-point that moves toward {('the counter-offer' if opponent_offer else 'a fair split')}.",
        "concession": concede,
        "rationale": f"Balancing {party.get('objective','our objective')} against reaching a deal.",
        "accept_opponent": concede >= 74,
    }


class Negotiation:
    async def _offer(self, party: Dict[str, str], opponent: Dict[str, str], topic: str,
                     opponent_offer: str, round_idx: int) -> Dict[str, Any]:
        sys = (
            f"You are {party['name']} in a negotiation. Your objective: {party['objective']}. "
            "Negotiate firmly but move toward a deal as rounds progress."
        )
        user = (
            f"Topic: {topic}\nOpponent ({opponent['name']}) last offer: {opponent_offer or 'none yet'}\n"
            f"Round {round_idx + 1}. Make your offer. Return JSON "
            '{"offer": str, "concession": number(0-100, how far you moved toward them), '
            '"rationale": str, "accept_opponent": bool}'
        )
        data, res = await gateway.chat_json(
            [{"role": "system", "content": sys}, {"role": "user", "content": user}],
            fallback=lambda: _fallback_offer(party, round_idx, opponent_offer),
            module="senate", use_reasoning=False, max_tokens=260,
        )
        if not isinstance(data, dict):
            data = _fallback_offer(party, round_idx, opponent_offer)
        data.setdefault("concession", 50)
        data.setdefault("accept_opponent", False)
        return {"party": party["name"], "provider": res.provider, "model": res.model,
                "tokens": res.usage.get("total_tokens", 0), **data}

    async def negotiate(self, topic: str, *, party_a: Dict[str, str], party_b: Dict[str, str],
                        rounds: int = 3, scope: str = "org") -> Dict[str, Any]:
        t0 = time.perf_counter()
        rounds = max(1, min(5, rounds))
        transcript: List[Dict[str, Any]] = []
        settled_round = 0
        last_a = last_b = ""
        tokens = 0
        for r in range(rounds):
            a = await self._offer(party_a, party_b, topic, last_b, r)
            b = await self._offer(party_b, party_a, topic, a["offer"], r)
            last_a, last_b = a["offer"], b["offer"]
            tokens += a.get("tokens", 0) + b.get("tokens", 0)
            gap = abs(float(a.get("concession", 50)) - float(b.get("concession", 50)))
            converged = (a.get("accept_opponent") and b.get("accept_opponent")) or (
                float(a.get("concession", 0)) >= 60 and float(b.get("concession", 0)) >= 60 and gap <= 25
            )
            transcript.append({"round": r + 1, "offers": [a, b], "gap": round(gap, 1), "converged": converged})
            if converged:
                settled_round = r + 1
                break

        settled = settled_round > 0
        verdict_user = (
            f"Topic: {topic}\nParties: {party_a['name']} vs {party_b['name']}\n"
            f"Final offers: {party_a['name']}={last_a} | {party_b['name']}={last_b}\n"
            "As the neutral Mediator, state the settlement (or the remaining gap). Return JSON "
            '{"settled": bool, "settlement": str, "who_conceded_more": str, "fairness": number}'
        )
        verdict, vres = await gateway.chat_json(
            [{"role": "system", "content": "You are a neutral deal Mediator. Be concrete and fair."},
             {"role": "user", "content": verdict_user}],
            fallback=lambda: {
                "settled": settled,
                "settlement": (f"Deal reached in {settled_round} round(s): both parties met near the mid-point."
                               if settled else "Impasse: parties remain apart; escalate to leadership."),
                "who_conceded_more": party_a["name"] if last_a else party_b["name"],
                "fairness": 0.8 if settled else 0.4,
            },
            module="senate", max_tokens=260,
        )
        if not isinstance(verdict, dict):
            verdict = {"settled": settled, "settlement": "See transcript.", "fairness": 0.6}
        verdict["settled"] = bool(verdict.get("settled", settled))
        tokens += vres.usage.get("total_tokens", 0)

        try:
            await cortex.remember(
                f"NEGOTIATION on '{topic[:70]}': {verdict.get('settlement','')[:120]}",
                scope=scope, kind="decision", importance=0.7, source="senate-negotiation",
            )
        except Exception:
            pass

        return {
            "topic": topic,
            "parties": [party_a, party_b],
            "rounds_used": settled_round or rounds,
            "max_rounds": rounds,
            "settled": verdict["settled"],
            "transcript": transcript,
            "verdict": verdict,
            "metrics": {
                "settled": verdict["settled"],
                "rounds_to_settle": settled_round or None,
                "efficiency": round(1.0 - (settled_round or rounds) / (rounds + 1), 2),
                "tokens": tokens,
            },
            "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 1),
        }


negotiation = Negotiation()
