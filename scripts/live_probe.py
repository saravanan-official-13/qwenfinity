"""QWENFINITY — live provider probe.

Makes ONE minimal call per capability against each real provider so we can verify
that the Qwen model plane actually works with the configured keys, and record
exactly which providers/models are live. Safe to run repeatedly (tiny prompts).

Usage:
    ./.venv/bin/python scripts/live_probe.py
"""

from __future__ import annotations

import asyncio
import os
import sys

# Ensure the project root is importable when run as a script.
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# Never force mock for the probe — we want the real providers.
os.environ.pop("QWENFINITY_FORCE_MOCK", None)

from qwenfinity.config import settings  # noqa: E402
from qwenfinity.gateway.dashscope_openai import DashScopeOpenAIProvider  # noqa: E402
from qwenfinity.gateway.dashscope_anthropic import DashScopeAnthropicProvider  # noqa: E402


async def _try(label, coro):
    try:
        res = await coro
        text = getattr(res, "text", "")
        dim = getattr(res, "dim", None)
        detail = (text[:70].replace("\n", " ") if text else (f"dim={dim}" if dim else "ok"))
        print(f"  ✅ {label:38s} model={getattr(res,'model','?'):32s} :: {detail}")
        return True
    except Exception as exc:  # noqa: BLE001
        print(f"  ❌ {label:38s} {type(exc).__name__}: {str(exc)[:90]}")
        return False


async def main() -> None:
    print("=" * 78)
    print("QWENFINITY LIVE PROVIDER PROBE")
    print("=" * 78)
    print(f"DashScope key set   : {bool(settings.dashscope_api_key)}  enabled={settings.dashscope_enabled}")
    print(f"OpenAI-compat base  : {settings.dashscope_openai_base_url}")
    print(f"Anthropic-compat base: {settings.dashscope_anthropic_base_url}")
    print("-" * 78)

    msgs = [{"role": "user", "content": "Reply with exactly: QWENFINITY online."}]

    dso = DashScopeOpenAIProvider()
    print(f"\n[Qwen Cloud · OpenAI-compatible]  (available={dso.available()})")
    if dso.available():
        await _try("DashScope OpenAI chat", dso.chat(msgs, max_tokens=20))
        await _try("DashScope OpenAI embed", dso.embed(["invoice overdue"], dim=256))

    dsa = DashScopeAnthropicProvider()
    print(f"\n[Qwen Cloud · Anthropic-compatible]  (available={dsa.available()})")
    if dsa.available():
        await _try("DashScope Anthropic chat", dsa.chat(msgs, max_tokens=20))

    print("\nDone. (Failures above simply mean QWENFINITY will fail over to the next provider.)")


if __name__ == "__main__":
    asyncio.run(main())
