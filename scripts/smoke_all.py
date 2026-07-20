"""End-to-end offline smoke test of every QWENFINITY module.

Runs the whole suite deterministically (forces the offline engine) so it is a fast,
network-free health check for CI or a pre-demo sanity pass.

Usage:
    QWENFINITY_FORCE_MOCK=1 ./.venv/bin/python scripts/smoke_all.py
"""

from __future__ import annotations

import asyncio
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QWENFINITY_FORCE_MOCK", "1")
# Isolate to a throwaway data dir so the smoke test never clobbers the demo
# Cortex store or leave reel artifacts behind.
os.environ.setdefault("QWENFINITY_DATA_DIR", tempfile.mkdtemp(prefix="qwenfinity_smoke_"))

from qwenfinity.autopilot import autopilot  # noqa: E402
from qwenfinity.cortex import cortex  # noqa: E402
from qwenfinity.edge import mesh  # noqa: E402
from qwenfinity.senate import senate  # noqa: E402
from qwenfinity.studio import ReelSpec, reel_studio, studio  # noqa: E402
from qwenfinity.studio.render import renderer  # noqa: E402
from qwenfinity.common import telemetry  # noqa: E402


def ok(label: str, cond: bool) -> None:
    print(f"  {'✅' if cond else '❌'} {label}")
    if not cond:
        raise SystemExit(f"SMOKE FAILED: {label}")


async def main() -> None:
    print("QWENFINITY end-to-end smoke (offline engine)\n" + "-" * 50)

    # Cortex
    cortex.clear()
    await cortex.remember("Globex invoices escalate to Finance lead", scope="team:finance", importance=0.7)
    await cortex.remember("Offsite is in Lisbon", scope="org", importance=0.2)
    hits = await cortex.recall("vendor invoice escalation", scopes=["team:finance", "org"], top_k=2)
    ok("Cortex remember+recall", hits and hits[0][0].scope == "team:finance")
    ok("Cortex forgetting model", cortex.forget(horizon_hours=100000, dry_run=True)["forgotten_count"] >= 0)

    # Senate
    dec = await senate.deliberate("Should we migrate billing to active-active?", rounds=1)
    ok("Senate consensus", bool(dec["consensus"].get("decision")))
    ok("Senate measures uplift vs baseline", dec["metrics"]["coverage_gain_x"] >= 0)

    # Autopilot (pause + resume)
    snap = await autopilot.start("invoice_to_payment", {"text": "Invoice INV-1 from Globex for USD 4200 net-30"})
    ok("Autopilot pauses at human checkpoint", snap["status"] == "paused")
    snap2 = await autopilot.resume(snap["id"], {"decision": "approve"})
    ok("Autopilot resumes to completion", snap2["status"] == "completed" and snap2["result"]["outcome"] == "paid")

    # Studio
    prod = await studio.produce("Engineer saves an outage on day one", scenes=3, budget_tokens=9000)
    ok("Studio produces storyboard", len(prod["storyboard"]) == prod["planned_scenes"])
    ok("Studio stays within token budget", prod["budget"]["within_budget"])
    ok("Studio narration audio", bool(prod["narration"].get("audio_b64")))

    # Studio reel producer (topic -> script -> voiceover -> footage -> subs -> MP4)
    reel = await reel_studio.produce(ReelSpec(
        topic="why small daily habits beat motivation", max_segments=3,
        budget_chars=300, aspect="9:16", fps=16, ken_burns=False,
    ))
    ok("Reel builds timed subtitles", len(reel["segments"]) >= 2)
    ok("Reel stays within char budget", reel["ledger"]["within_char_budget"])
    if renderer.available():
        ok("Reel renders a real MP4", reel["video"].get("file") == "reel.mp4")
    else:
        print("  ⚠️  ffmpeg absent — reel emitted frames+voice+subs (no MP4)")

    # Edge
    sweep = await mesh.sweep(mesh.scenarios())
    ok("Edge mesh sweep", sweep["count"] == 4)
    ok("Edge offline fallback used", sweep["local_calls"] >= 1)
    ok("Edge privacy redaction", any(r["privacy"].get("redacted") for r in sweep["results"]))

    print("-" * 50)
    print(f"Telemetry: {telemetry.summary()['calls_total']} gateway calls recorded.")
    print("ALL SMOKE CHECKS PASSED ✅")


if __name__ == "__main__":
    asyncio.run(main())
