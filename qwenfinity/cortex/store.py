"""QWENFINITY Cortex — the organization-wide memory fabric (MemoryAgent track).

Provides embedding-indexed semantic memory with:
  * write / recall over scoped memories (org / team / user)
  * importance + recency + frequency re-ranking on recall
  * *timely forgetting*: an importance-weighted exponential-decay retention model
    that prunes stale, low-value memories while protecting critical ones
  * memory consolidation: summarize clusters of low-level memories into higher
    level ones via the Qwen model plane

Embeddings come from the Gateway (text-embedding-v3 on Qwen Cloud / DashScope, or
the deterministic offline embedder).
"""

from __future__ import annotations

import json
import re
import time
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

from ..config import settings
from ..gateway import gateway

HALF_LIFE_HOURS = 24.0 * 14      # 14 days
FORGET_THRESHOLD = 0.35
PIN_IMPORTANCE = 0.8             # memories at/above this are never auto-forgotten


@dataclass
class MemoryItem:
    id: str
    text: str
    scope: str                    # "org" | "team:ops" | "user:alice"
    kind: str                     # fact | preference | event | decision | insight
    importance: float
    source: str                   # originating module
    created_ts: float
    last_access_ts: float
    access_count: int = 0
    metadata: Dict[str, Any] = field(default_factory=dict)
    embedding: List[float] = field(default_factory=list)

    def public(self) -> Dict[str, Any]:
        d = asdict(self)
        d.pop("embedding", None)
        d["age_hours"] = round((time.time() - self.created_ts) / 3600.0, 2)
        d["retention"] = round(retention(self, time.time()), 3)
        return d


def _fit(vec: List[float], dim: int) -> List[float]:
    """Truncate/zero-pad a stored vector to ``dim`` (defensive dimension guard)."""
    if len(vec) == dim:
        return vec
    v = list(vec[:dim])
    if len(v) < dim:
        v = v + [0.0] * (dim - len(v))
    return v


def _embed_source(emb: Any) -> str:
    """Stable identifier of the embedding space a vector was produced in.

    Cosine similarity is only meaningful between vectors from the *same* model,
    so recall uses this to detect (and heal) memories embedded by a different
    provider than the live query embedder.
    """
    return f"{getattr(emb, 'provider', '?')}:{getattr(emb, 'model', '?')}"


def retention(item: MemoryItem, now: float) -> float:
    """Importance-weighted exponential-decay retention in [0, 1]."""
    age_h = max(0.0, (now - item.last_access_ts) / 3600.0)
    base = 0.5 ** (age_h / HALF_LIFE_HOURS)
    reinforcement = min(0.3, 0.04 * item.access_count)
    r = 0.5 * item.importance + 0.5 * base + reinforcement
    return float(max(0.0, min(1.0, r)))


class CortexStore:
    def __init__(self, path: Optional[Path] = None) -> None:
        self.path = path or (settings.data_dir / "cortex.json")
        self.items: Dict[str, MemoryItem] = {}
        self._matrix: Optional[np.ndarray] = None
        self._ids: List[str] = []
        self._load()

    # ------------------------------- io -------------------------------- #
    def _load(self) -> None:
        if self.path.exists():
            try:
                raw = json.loads(self.path.read_text())
                for d in raw.get("items", []):
                    item = MemoryItem(**d)
                    self.items[item.id] = item
                self._reindex()
            except Exception:
                self.items = {}

    def _save(self) -> None:
        data = {"items": [asdict(i) for i in self.items.values()]}
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data))
        tmp.replace(self.path)

    def _reindex(self) -> None:
        self._ids = [i for i, it in self.items.items() if it.embedding]
        if self._ids:
            self._matrix = np.array([self.items[i].embedding for i in self._ids], dtype=np.float32)
        else:
            self._matrix = None

    # ----------------------------- write ------------------------------- #
    async def remember(
        self,
        text: str,
        *,
        scope: str = "org",
        kind: str = "fact",
        importance: float = 0.5,
        source: str = "api",
        metadata: Optional[Dict[str, Any]] = None,
        supersede: bool = True,
    ) -> MemoryItem:
        emb = await gateway.embed([text], module="cortex")
        now = time.time()
        meta = dict(metadata or {})
        # Tag the embedding's origin so recall can detect and heal cross-provider
        # vector-space mismatches (mock vs DashScope).
        meta["embed_source"] = _embed_source(emb)
        item = MemoryItem(
            id=str(uuid.uuid4())[:12],
            text=text,
            scope=scope,
            kind=kind,
            importance=float(max(0.0, min(1.0, importance))),
            source=source,
            created_ts=now,
            last_access_ts=now,
            access_count=0,
            metadata=meta,
            embedding=emb.vectors[0],
        )
        # Timely forgetting of OUTDATED info: if this closely restates an existing
        # memory in the same scope but differs (e.g. a changed number/term/date),
        # retire the older one as superseded so recall never returns stale facts.
        superseded = self._supersede_conflicts(item) if supersede else []
        if superseded:
            item.metadata["supersedes"] = superseded
        self.items[item.id] = item
        self._reindex()
        self._save()
        return item

    # --------------------- contradiction / supersede ------------------- #
    @staticmethod
    def _differs(a: str, b: str) -> bool:
        """Heuristic: same subject but a differing salient token (number/term)."""
        def sal(t: str):
            return set(re.findall(r"\d[\d,\.]*|net-\d+|\b[A-Z]{2,}\b", t))
        return sal(a) != sal(b)

    def _supersede_conflicts(self, item: MemoryItem, threshold: float = 0.86) -> List[str]:
        if not item.embedding:
            return []
        qv = np.array(item.embedding, dtype=np.float32)
        retired: List[str] = []
        for other in list(self.items.values()):
            if other.scope != item.scope or other.metadata.get("superseded_by") or not other.embedding:
                continue
            sim = float(np.array(_fit(other.embedding, qv.shape[0]), dtype=np.float32) @ qv)
            if sim >= threshold and self._differs(item.text, other.text):
                other.metadata["superseded_by"] = item.id
                other.importance = round(other.importance * 0.4, 3)
                retired.append(other.id)
        return retired

    def contradictions(self, *, threshold: float = 0.86) -> List[Dict[str, Any]]:
        """Surface superseded (outdated) memories and what replaced them."""
        out = []
        for it in self.items.values():
            sup = it.metadata.get("superseded_by")
            if sup and sup in self.items:
                out.append({
                    "outdated": {"id": it.id, "text": it.text, "scope": it.scope},
                    "current": {"id": sup, "text": self.items[sup].text},
                })
        return out

    def _is_active(self, it: MemoryItem) -> bool:
        return not it.metadata.get("superseded_by")

    async def remember_many(self, texts: List[str], **kw: Any) -> List[MemoryItem]:
        out = []
        for t in texts:
            out.append(await self.remember(t, **kw))
        return out

    # -------------------- cross-provider embedding heal ---------------- #
    async def _heal_embeddings(self, items: List[MemoryItem], target_source: str) -> int:
        """Re-embed any items not already in ``target_source``'s vector space.

        Keeps the store coherent when the active embedder changes (e.g. a store
        seeded offline is later queried live, or an embed provider fails over).
        Returns the number of memories re-embedded.
        """
        stale = [it for it in items if it.metadata.get("embed_source") != target_source]
        if not stale:
            return 0
        emb = await gateway.embed([it.text for it in stale], module="cortex")
        # Only trust the re-embed if it actually came from the target space; a
        # further fallback would just reintroduce a mismatch, so skip in that case.
        if _embed_source(emb) != target_source or len(emb.vectors) != len(stale):
            return 0
        for it, vec in zip(stale, emb.vectors):
            it.embedding = vec
            it.metadata["embed_source"] = target_source
        self._reindex()
        self._save()
        return len(stale)

    # ----------------------------- recall ------------------------------ #
    def _scope_match(self, item_scope: str, scopes: List[str]) -> bool:
        return item_scope in scopes

    async def recall(
        self,
        query: str,
        *,
        scopes: Optional[List[str]] = None,
        top_k: int = 5,
        kinds: Optional[List[str]] = None,
        touch: bool = True,
    ) -> List[Tuple[MemoryItem, float, Dict[str, float]]]:
        if not self.items:
            return []
        scopes = scopes or ["org"]
        q = await gateway.embed([query], module="cortex")
        qv = np.array(q.vectors[0], dtype=np.float32)
        qd = qv.shape[0]
        now = time.time()

        candidates = [
            (i, it)
            for i, it in self.items.items()
            if self._scope_match(it.scope, scopes) and (kinds is None or it.kind in kinds)
            and it.embedding and self._is_active(it)
        ]
        if not candidates:
            return []

        # Heal cross-provider vector-space mismatches: if any candidate was
        # embedded by a different model than the live query embedder, re-embed it
        # so cosine similarity is meaningful. Amortized one-time cost per switch.
        await self._heal_embeddings([it for _, it in candidates], _embed_source(q))
        # Fit every stored embedding to the query dimension so historical vectors
        # (possibly embedded by another provider/dimension) never break the matrix.
        mat = np.array([_fit(it.embedding, qd) for _, it in candidates], dtype=np.float32)
        # cosine (vectors are already normalized, but guard against zero norms)
        qnorm = float(np.linalg.norm(qv)) or 1.0
        mnorm = np.linalg.norm(mat, axis=1)
        denom = mnorm * qnorm
        sims = (mat @ qv) / np.where(denom == 0, 1.0, denom)

        scored: List[Tuple[MemoryItem, float, Dict[str, float]]] = []
        for (mid, it), sim in zip(candidates, sims):
            rec = retention(it, now)
            freq = min(1.0, it.access_count / 10.0)
            score = 0.62 * float(sim) + 0.18 * it.importance + 0.12 * rec + 0.08 * freq
            scored.append((it, score, {"similarity": round(float(sim), 3), "recency": round(rec, 3), "importance": it.importance}))
        scored.sort(key=lambda x: x[1], reverse=True)
        top = scored[:top_k]
        if touch:
            for it, _, _ in top:
                it.access_count += 1
                it.last_access_ts = now
            self._save()
        return top

    # ---------------------- budgeted / context-window ------------------ #
    @staticmethod
    def _tok(text: str) -> int:
        return max(1, len(text) // 4 + 1)

    async def recall_budgeted(
        self,
        query: str,
        *,
        token_budget: int = 200,
        scopes: Optional[List[str]] = None,
        top_k: int = 30,
    ) -> Dict[str, Any]:
        """Recall the most VALUABLE memories that fit within a token budget.

        Directly addresses the MemoryAgent track's ask: *recalling critical
        memories within limited context windows*. Ranks candidates by relevance,
        then greedily packs by value-per-token so the returned set maximizes value
        under the cap (a knapsack-style context assembler).
        """
        ranked = await self.recall(query, scopes=scopes, top_k=top_k, touch=False)
        packed: List[Dict[str, Any]] = []
        used = 0
        by_value_density = sorted(ranked, key=lambda r: r[1] / self._tok(r[0].text), reverse=True)
        for it, score, signals in by_value_density:
            cost = self._tok(it.text)
            if used + cost > token_budget:
                continue
            used += cost
            packed.append({**it.public(), "score": round(score, 4), "tokens": cost})
        packed.sort(key=lambda x: x["score"], reverse=True)
        considered = len(ranked)
        return {
            "query": query,
            "token_budget": token_budget,
            "tokens_used": used,
            "utilization_pct": round(100.0 * used / max(1, token_budget), 1),
            "selected": packed,
            "selected_count": len(packed),
            "considered_count": considered,
            "dropped_count": max(0, considered - len(packed)),
        }

    # ---------------------------- forgetting --------------------------- #
    def forget(self, *, horizon_hours: float = 0.0, dry_run: bool = False) -> Dict[str, Any]:
        """Prune low-retention memories. ``horizon_hours`` simulates time passing
        so forgetting is demoable without waiting real days."""
        now = time.time() + horizon_hours * 3600.0
        forgotten: List[Dict[str, Any]] = []
        kept = 0
        for it in list(self.items.values()):
            r = retention(it, now)
            if r < FORGET_THRESHOLD and it.importance < PIN_IMPORTANCE:
                forgotten.append({"id": it.id, "text": it.text, "retention": round(r, 3), "kind": it.kind})
                if not dry_run:
                    del self.items[it.id]
            else:
                kept += 1
        if forgotten and not dry_run:
            self._reindex()
            self._save()
        return {
            "forgotten_count": len(forgotten),
            "kept_count": kept,
            "forgotten": forgotten,
            "horizon_hours": horizon_hours,
            "dry_run": dry_run,
        }

    # --------------------------- consolidation ------------------------- #
    async def consolidate(self, scope: str = "org", *, max_items: int = 8) -> Dict[str, Any]:
        """Summarize several low-importance memories in a scope into one insight."""
        pool = [it for it in self.items.values() if it.scope == scope and it.importance < 0.7]
        pool.sort(key=lambda it: it.created_ts)
        pool = pool[:max_items]
        if len(pool) < 2:
            return {"consolidated": False, "reason": "not enough low-value memories"}
        bullet = "\n".join(f"- ({it.kind}) {it.text}" for it in pool)
        prompt = (
            "Consolidate the following raw memories into ONE concise, higher-level "
            "insight (max 2 sentences) that preserves what matters for future decisions:\n"
            f"{bullet}"
        )
        res = await gateway.chat_text(prompt, system="You are the Cortex memory consolidator.", module="cortex")
        insight = await self.remember(
            res.text.strip()[:400],
            scope=scope,
            kind="insight",
            importance=0.72,
            source="cortex-consolidate",
            metadata={"consolidated_from": [it.id for it in pool]},
        )
        return {
            "consolidated": True,
            "insight": insight.public(),
            "source_count": len(pool),
            "provider": res.provider,
            "model": res.model,
        }

    # ------------------------------ stats ------------------------------ #
    def stats(self) -> Dict[str, Any]:
        now = time.time()
        by_scope: Dict[str, int] = {}
        by_kind: Dict[str, int] = {}
        for it in self.items.values():
            by_scope[it.scope] = by_scope.get(it.scope, 0) + 1
            by_kind[it.kind] = by_kind.get(it.kind, 0) + 1
        avg_ret = round(np.mean([retention(it, now) for it in self.items.values()]), 3) if self.items else 0.0
        return {
            "total": len(self.items),
            "by_scope": by_scope,
            "by_kind": by_kind,
            "avg_retention": float(avg_ret),
        }

    def all(self, scope: Optional[str] = None) -> List[Dict[str, Any]]:
        items = self.items.values()
        if scope:
            items = [i for i in items if i.scope == scope]
        return [i.public() for i in sorted(items, key=lambda x: x.created_ts, reverse=True)]

    def clear(self) -> None:
        self.items = {}
        self._reindex()
        self._save()


cortex = CortexStore()
