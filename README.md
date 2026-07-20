# QWENFINITY — The Autonomous Enterprise Nervous System on Qwen Cloud

> **One agent suite that spans all five tracks of the Global AI Hackathon with Qwen Cloud** —
> the five tracks are five **pipelines**, orchestrated by **Raiden**, wired to a single
> provider-abstracted Qwen Cloud model plane. Infinite agents, one goal.
>
> **Raiden** — the orchestrator — is itself the six moves it conducts:
> **R**ecall · **A**ssess · **I**nfer · **D**irect · **E**xecute · **N**arrate.
>
> <sub>(Python package: `qwenfinity` · product brand: QWENFINITY · orchestrator: Raiden.)</sub>

[![License: Apache 2.0](https://img.shields.io/badge/License-Apache_2.0-blue.svg)](./LICENSE)
&nbsp;Python 3.12+ &nbsp;·&nbsp; FastAPI &nbsp;·&nbsp; Qwen Cloud / Alibaba Cloud DashScope

---

## Why one suite instead of five demos

A real enterprise needs a **memory**, a **decision-making body**, **operational
hands**, a **communications studio**, and **senses at the edge**. Those are exactly
the five hackathon tracks — so QWENFINITY builds them as five **pipelines** of one product that
share memory, telemetry, and one Qwen Cloud gateway, all fired by the **Raiden** orchestrator.

| Hackathon track | RAIDEN action | Pipeline | What it does |
|---|---|---|---|
| **MemoryAgent** | **R**ecall | **🧠 Cortex** | Embedding-indexed org memory with importance-decay *forgetting* & consolidation |
| **EdgeAgent** | **A**ssess | **📡 Edge** | Edge-cloud device mesh with **privacy redaction** & **offline degradation** |
| **Agent Society** | **I**nfer | **🏛 Senate** | Specialist Qwen agents debate → negotiate → consensus, **measured vs a 1-agent baseline** |
| **Autopilot Agent** | **E**xecute | **⚙️ Autopilot** | End-to-end business workflows with **real human-in-the-loop** pause/resume + audit |
| **AI Showrunner** | **N**arrate | **🎬 Studio** | brief → script → storyboard → video → narration, under a **token budget** |

The **D**irect action is **Raiden** itself — the orchestrator that reads one goal, plans which
pipelines to engage, threads context between them, and returns a single synthesis (each
pipeline's output also lands in its own tab, and every success is cached in the **Gallery**).

All five sit on the **🔌 QWENFINITY Gateway** — one Qwen Cloud model plane that speaks **both the
OpenAI and the Anthropic wire protocols** to Alibaba Cloud DashScope, calls native DashScope
REST for generative media, and fails over to a deterministic offline engine so the suite is
*always* fully functional.

---

## Architecture

```mermaid
flowchart TB
    UI["Enterprise Control Center<br/>(web dashboard)"] --> API["FastAPI control plane<br/>qwenfinity/api"]

    subgraph Modules["Five track modules"]
      CX["🧠 Cortex<br/>MemoryAgent"]
      SN["🏛 Senate<br/>Agent Society"]
      AP["⚙️ Autopilot<br/>Autopilot Agent"]
      ST["🎬 Studio<br/>AI Showrunner"]
      ED["📡 Edge<br/>EdgeAgent"]
    end

    API --> CX & SN & AP & ST & ED
    SN -. grounds decisions .-> CX
    AP -. writes events .-> CX
    ED -. writes events .-> CX
    ST -. remembers productions .-> CX

    CX & SN & AP & ST & ED --> GW["🔌 QWENFINITY Gateway<br/>capability router + failover + telemetry"]

    GW --> P1["Qwen Cloud · OpenAI-compatible<br/>qwen-plus · qwen-vl-plus · text-embedding-v3"]
    GW --> P2["Qwen Cloud · native DashScope REST<br/>Wan · HappyHorse · CosyVoice"]
    GW --> P3["Qwen Cloud · Anthropic-compatible<br/>qwen3-max"]
    GW --> P4["Deterministic offline engine<br/>(always-on fallback)"]

    P1 -. HTTPS .-> AC["Alibaba Cloud<br/>DashScope / OSS / ECS"]
    P2 -. HTTPS .-> AC
    P3 -. HTTPS .-> AC
```

**Failover order** (per capability, configurable via `QWENFINITY_ORDER_*`):
`DashScope OpenAI → DashScope Anthropic → offline`. Every call is
timed and traced; the dashboard shows **which Qwen model served each request, live**.

---

## Quickstart

```bash
cd Project
python3.12 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env        # paste your DASHSCOPE_API_KEY

python -m qwenfinity              # → http://localhost:8000  (dashboard + API + /docs)
```

No key? It still runs — everything falls back to the deterministic offline engine:

```bash
./scripts/run.sh mock       # forced-offline demo
./scripts/run.sh smoke      # end-to-end smoke over every module
./scripts/run.sh probe      # probe which real Qwen Cloud providers are live
./scripts/run.sh reel "why habits beat motivation"   # produce one reel → MP4
./scripts/run.sh test       # pytest (63 tests)
./scripts/run.sh seed       # seed Cortex with demo memories
```

---

## The Qwen Cloud model plane (one abstraction, dual protocol)

QWENFINITY reaches Qwen models on **Alibaba Cloud DashScope** (International / Singapore)
through **both** compatibility modes plus native REST, behind one gateway:

- OpenAI-compatible → `https://dashscope-intl.aliyuncs.com/compatible-mode/v1`
  (`qwen-plus`, `qwen-vl-plus`, `text-embedding-v3`)
- Anthropic-compatible → `https://dashscope-intl.aliyuncs.com/apps/anthropic`
  (`qwen3-max`)
- Native DashScope REST → `https://dashscope-intl.aliyuncs.com/api/v1`
  (**Wan** image · **HappyHorse** video · **CosyVoice** speech)

| Capability | Qwen Cloud model |
|---|---|
| chat / reasoning | `qwen-plus` · `qwen3-max` |
| vision / OCR / doc | `qwen-vl-plus` / `qwen-vl-max` |
| embeddings | `text-embedding-v3` (512-d) |
| image / video / speech | `wan2.6-t2i` · `happyhorse-1.1-t2v` · `cosyvoice-v3-plus` |

> **Proof of Alibaba Cloud usage:** `qwenfinity/gateway/alibaba_cloud.py` calls DashScope
> services directly; the running app exposes `GET /api/proof/alibaba-cloud`. See
> [Submission/Documents/03_DEPLOYMENT_ALIBABA_CLOUD.md](../Submission/Documents/03_DEPLOYMENT_ALIBABA_CLOUD.md).

---

## What each module actually does

- **🧠 Cortex** — `remember/recall/forget/consolidate`. Recall ranks by
  `cosine × importance × retention × frequency`. Forgetting uses an
  importance-weighted exponential-decay retention model (pinned high-importance
  memories are protected). Embeddings are canonicalized to one dimension across
  providers so the vector store never breaks.
- **🏛 Senate** — five roles (Analyst, Strategist, Risk Officer, Engineer, Devil's
  Advocate) argue over N rounds; a Facilitator negotiates consensus. It runs a
  **single-agent baseline** and reports the **coverage uplift** and
  considerations-per-1k-tokens — the measurable efficiency the track asks for.
- **⚙️ Autopilot** — four real workflows (invoice→payment, alert→remediation,
  resume→interview, inquiry→quote). High-stakes steps **suspend the live coroutine**
  at a human checkpoint and resume on approval — genuine human-in-the-loop across
  HTTP requests, with a full audit trail and VLM document intake.
- **🎬 Studio** — two production modes on the Qwen Cloud media plane:
  - *Reel producer* — an autonomous short-form video pipeline: topic → script +
    visual keywords + hashtags (qwen-plus) → voiceover (CosyVoice) → per-segment footage
    (Wan/qwen-image, stock, or rendered) → own timed subtitles → **a real assembled
    vertical MP4** (ffmpeg: Ken-Burns + burned captions + audio mux). Renders a
    playable video even fully offline, and upgrades to real Qwen media when a key exists.
  - *Short-drama* — a `TokenBudget` planner sizes the production, then runs script →
    storyboard → clips (HappyHorse) → narration, returning a full budget ledger.
- **📡 Edge** — devices choose their inference path from live link quality
  (`online→cloud`, `degraded→cloud+timeout`, `offline→on-device`), redact PII on
  device before any upload, and degrade gracefully with zero network.

---

## Project layout

```
Project/
├── qwenfinity/
│   ├── gateway/         # provider-abstracted Qwen Cloud plane (dashscope openai+anthropic, native REST, offline)
│   │   └── alibaba_cloud.py   # native DashScope REST (Wan/HappyHorse/CosyVoice) + PROOF
│   ├── cortex/          # MemoryAgent
│   ├── senate/          # Agent Society
│   ├── autopilot/       # Autopilot Agent (workflow engine + tools)
│   ├── studio/          # AI Showrunner (token-budget pipeline)
│   ├── edge/            # EdgeAgent (mesh + privacy)
│   ├── common/          # telemetry
│   ├── api/             # FastAPI app + routers
│   └── config.py        # models, provider order, settings
├── web/                 # enterprise dashboard (no build step)
├── scripts/             # run / smoke / probe / seed
├── tests/               # 63 pytest tests (offline, deterministic)
└── requirements.txt
```

## Testing

```bash
QWENFINITY_FORCE_MOCK=1 ./.venv/bin/python -m pytest    # 63 passed
```

## License

Apache-2.0 — see [LICENSE](./LICENSE).
