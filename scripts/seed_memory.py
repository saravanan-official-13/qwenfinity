"""Seed QWENFINITY Cortex with a realistic enterprise memory set for demos.

Usage:
    ./.venv/bin/python scripts/seed_memory.py
"""

from __future__ import annotations

import asyncio
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from qwenfinity.cortex import cortex  # noqa: E402

SEED = [
    ("Globex Corp is a strategic vendor; escalate their invoices to the Finance lead.", "team:finance", "preference", 0.75),
    ("Acme Corp requires SOC2 evidence before any contract renewal.", "team:sales", "fact", 0.72),
    ("Our payment policy: invoices above $1,000 require human approval.", "team:finance", "fact", 0.9),
    ("The checkout service had two SEV-2 latency incidents last quarter; root cause was threadpool saturation.", "team:ops", "event", 0.6),
    ("Standard enterprise plan is priced at $2,500/seat-year with volume discounts above 200 seats.", "team:sales", "fact", 0.68),
    ("Jordan Lee (candidate) has 7 years of payments-platform experience and led a k8s migration.", "team:hr", "event", 0.4),
    ("Leadership prioritises reversible, staged rollouts over big-bang launches.", "org", "preference", 0.82),
    ("The company standard cloud is Alibaba Cloud (ECS + OSS + Function Compute), Singapore region.", "org", "fact", 0.7),
    ("Customer TechNova asked about SSO, audit logs and a 99.9% SLA for 250 seats.", "team:sales", "event", 0.5),
    ("Security policy: PII must be redacted at the edge before any cloud transmission.", "org", "fact", 0.88),
    ("The Q2 offsite is scheduled in Lisbon; unrelated to production decisions.", "org", "event", 0.2),
    ("Data-migration project 'Helios' is behind schedule by two weeks due to a schema mismatch.", "team:ops", "event", 0.55),
]


async def main() -> None:
    cortex.clear()
    for text, scope, kind, importance in SEED:
        await cortex.remember(text, scope=scope, kind=kind, importance=importance, source="seed")
    stats = cortex.stats()
    print(f"Seeded {stats['total']} memories across scopes {stats['by_scope']}")
    print(f"Average retention: {stats['avg_retention']}")


if __name__ == "__main__":
    asyncio.run(main())
