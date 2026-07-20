"""Gateway: provider failover, canonical embedding dimension, telemetry, JSON parse."""

import numpy as np
import pytest

from qwenfinity.common import telemetry
from qwenfinity.config import settings
from qwenfinity.gateway import gateway
from qwenfinity.gateway.router import _extract_json, _fit_norm


@pytest.mark.asyncio
async def test_chat_text_records_telemetry():
    r = await gateway.chat_text("Summarize the migration plan.", system="You are the PM", module="t")
    assert r.text
    assert r.provider == "mock"  # forced offline
    assert telemetry.summary()["calls_total"] == 1


@pytest.mark.asyncio
async def test_embed_is_canonical_dimension():
    r = await gateway.embed(["alpha", "beta", "gamma"], module="t")
    assert r.dim == settings.embed_dim
    assert all(len(v) == settings.embed_dim for v in r.vectors)


@pytest.mark.asyncio
async def test_embed_has_lexical_signal():
    # The offline engine is a lexical (hash) embedder, so shared tokens -> higher
    # cosine. (Full semantic similarity is validated live in scripts/live_probe.py.)
    r = await gateway.embed(
        ["quarterly revenue report figures", "quarterly revenue report summary", "tropical beach holiday waves"],
        module="t",
    )
    v = np.array(r.vectors)
    sim_related = float(v[0] @ v[1])
    sim_unrelated = float(v[0] @ v[2])
    assert sim_related > sim_unrelated


@pytest.mark.asyncio
async def test_chat_json_falls_back_deterministically():
    data, res = await gateway.chat_json(
        [{"role": "user", "content": "give me data"}],
        fallback=lambda: {"ok": True, "n": 3},
        module="t",
    )
    assert data == {"ok": True, "n": 3}
    assert res.fallback is True


def test_extract_json_variants():
    assert _extract_json('{"a": 1}') == {"a": 1}
    assert _extract_json('```json\n{"a": 2}\n```') == {"a": 2}
    assert _extract_json("noise {\"a\": 3} trailing") == {"a": 3}
    assert _extract_json("not json at all") is None


def test_fit_norm_resizes_and_normalizes():
    v = _fit_norm([3.0, 4.0], 4)  # pad to 4, normalize
    assert len(v) == 4
    assert abs(sum(x * x for x in v) - 1.0) < 1e-6
    assert _fit_norm([1.0] * 10, 3) == pytest.approx([0.57735] * 3, rel=1e-3)


@pytest.mark.asyncio
async def test_media_capabilities_work_offline():
    img = await gateway.image("a control room", module="t")
    assert img.images and img.images[0].get("data_uri", "").startswith("data:image/svg")
    aud = await gateway.tts("hello world", module="t")
    assert aud.audio_b64 and aud.mime == "audio/wav"
    vid = await gateway.video("a short film", module="t", scenes=["a", "b"])
    assert vid.manifest.get("scenes")


def test_health_lists_all_providers():
    h = gateway.health()
    for p in ("dashscope_openai", "dashscope_anthropic", "mock"):
        assert p in h["providers"]
