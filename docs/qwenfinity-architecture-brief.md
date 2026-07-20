# QWENFINITY — Architecture Brief

> **QWENFINITY — The Autonomous Enterprise Nervous System on Qwen Cloud.**
> One FastAPI control plane fronts five agent organs that share one memory fabric
> and one provider-abstracted **Qwen Cloud** model plane, orchestrated by **Raiden**
> (Recall · Assess · Infer · Direct · Execute · Narrate).

| | |
|---|---|
| **Project** | QWENFINITY (Python package `qwenfinity`) |
| **Runtime** | Python 3.12 · FastAPI · Uvicorn (async) |
| **Model plane** | Qwen Cloud / Alibaba Cloud DashScope — OpenAI-compatible **and** Anthropic-compatible endpoints + native DashScope REST, with a deterministic offline fallback |
| **Deploy target** | Alibaba Cloud ECS + OSS + Function Compute (Singapore region) |
| **License** | Apache-2.0 |

---

## Table of contents

1. [Overview](#1-overview)
2. [Problem definition and business context](#2-problem-definition-and-business-context)
3. [System context diagram](#3-system-context-diagram)
4. [Container diagram](#4-container-diagram)
5. [Key request flows (sequence diagrams)](#5-key-request-flows)
6. [Data model](#6-data-model)
7. [Technology stack](#7-technology-stack)
8. [API endpoints](#8-api-endpoints)
9. [Deployment architecture](#9-deployment-architecture-on-alibaba-cloud)
10. [Document metadata](#10-document-metadata)

---

## 1. Overview

QWENFINITY models the five Qwen Cloud hackathon tracks not as five separate demos but as
the five **organs of one autonomous enterprise**, sharing memory, telemetry, and a
single Qwen gateway:

| Enterprise organ | Hackathon track | QWENFINITY module | Core capability |
|---|---|---|---|
| Memory | MemoryAgent | **Cortex** | Embedding recall + importance-weighted decay forgetting + consolidation |
| Decisions | Agent Society | **Senate** | Specialist agents debate → negotiate → consensus, measured vs a single-agent baseline |
| Operations | Autopilot Agent | **Autopilot** | Business workflows with a real resumable human-in-the-loop checkpoint + audit |
| Communications | AI Showrunner | **Studio** | brief → script → storyboard → video → narration → assembled MP4, under a token budget |
| Senses | EdgeAgent | **Edge** | Edge-cloud device mesh with on-device PII redaction + offline degradation |

The **Raiden orchestrator** reads one enterprise goal, plans which organs to engage,
threads context between them, and returns a single synthesis. Every organ calls the
**QWENFINITY Gateway** — one clean capability interface (`chat`, `reason`, `vision`,
`embed`, `image`, `video`, `tts`, `moderate`) that routes each request through an
ordered chain of Qwen Cloud providers with automatic failover, timing and tracing
every attempt, and degrades to a deterministic offline engine so the suite is
*always* fully functional.

---

## 2. Problem definition and business context

**Problems solved.** Modern enterprises run on fragmented point-tools: a CRM that
forgets context across teams, decisions made in unminuted meetings, back-office work
done by humans copying data between systems, communications produced by costly
agencies, and field/IoT data that never reaches the systems that could act on it.
Each gap leaks time and money, and none of it is auditable.

**Primary users.** A Head of Enterprise Operations (and the ops/RevOps team) who
needs one platform where AI agents *remember* context, *decide*, *execute* workflows,
*produce* communications, and *act* on field data — while keeping humans in control
and every AI decision auditable.

**Architectural drivers.**
- **Governed, observable AI** — every model call must expose which Qwen model and
  provider served it, its latency, and its token cost.
- **Resilience** — a missing key or a network blip must never crash the suite; the
  system degrades to a deterministic offline engine.
- **Portability** — modules must never bind to a vendor SDK, so the same code runs
  locally, offline, or on Alibaba Cloud by changing only environment variables.
- **Human control at the risky steps** — high-stakes actions pause for approval and
  produce an audit trail.

---

## 3. System context diagram

```mermaid
graph TD
    subgraph Users ["🌐 Enterprise users"]
        OP["👤 Ops / RevOps operator<br/>sets one goal, approves risky steps"]
    end

    subgraph QF ["📦 QWENFINITY — Autonomous Enterprise Nervous System"]
        APP["🎯 FastAPI control plane<br/>Raiden orchestrator + 5 organs + Gateway"]
    end

    QWEN(("☁️ Qwen Cloud / DashScope<br/>Alibaba Cloud · Singapore"))
    OSS[("📦 Alibaba Cloud OSS<br/>media + snapshots")]
    OFF(("⏻ Offline engine<br/>deterministic fallback"))

    OP -->|HTTPS REST /api| APP
    APP -->|HTTPS chat reason vision embed image video tts| QWEN
    APP -->|persist rendered media| OSS
    APP -->|failover when offline| OFF

    classDef user fill:#fff3e0,stroke:#ef6c00,color:#4e342e
    classDef system fill:#ede7f6,stroke:#5e35b1,color:#311b92
    classDef ext fill:#e8f5e9,stroke:#2e7d32,color:#1b5e20
    class OP user
    class APP system
    class QWEN,OSS,OFF ext
```

> QWENFINITY has exactly one external inference dependency: **Qwen Cloud (Alibaba Cloud
> DashScope)**. OSS is optional durable storage; the offline engine is an in-process
> fallback, not an external service.

---

## 4. Container diagram

```mermaid
graph TD
    subgraph Client ["🖥️ Browser"]
        UI["🎯 Control Center<br/>buildless SPA · Tailwind CDN + vanilla JS + Chart.js"]
    end

    subgraph Server ["🖥️ Alibaba Cloud ECS · uvicorn (single async loop)"]
        API["🎯 FastAPI app<br/>qwenfinity/api"]
        ORCH["🧩 Raiden orchestrator<br/>plan + run"]
        GUARD["🛡️ Guardian<br/>responsible-AI gate + budget"]
        TEL["📡 Telemetry + Health + Proof"]

        subgraph Organs ["Five agent organs"]
            CX["🧠 Cortex"]
            SN["🏛 Senate"]
            AP["⚙️ Autopilot"]
            ST["🎬 Studio"]
            ED["📡 Edge"]
        end

        GW["🔌 QWENFINITY Gateway<br/>capability router + failover + telemetry"]
        MEM[("💾 Cortex vector store<br/>NumPy cosine · 512-d · data/")]
    end

    QOAI(("💬 Qwen Cloud · OpenAI-compat<br/>qwen-plus · qwen-vl-plus · text-embedding-v3"))
    QANT(("🧠 Qwen Cloud · Anthropic-compat<br/>qwen3-max"))
    QMED(("🎥 Qwen Cloud · native REST<br/>Wan · HappyHorse · CosyVoice"))
    OFF(("⏻ Offline engine"))

    UI -->|HTTPS REST /api| API
    API --> ORCH --> GUARD
    ORCH --> CX & SN & AP & ST & ED
    SN & AP & ST & ED -->|read / write| CX
    CX --> MEM
    CX & SN & AP & ST & ED --> GW
    API --> TEL
    GW -->|1| QOAI
    GW -->|2| QANT
    GW -->|3| QMED
    GW -->|4| OFF

    classDef ui fill:#e0f2f1,stroke:#00897b,color:#004d40
    classDef svc fill:#ede7f6,stroke:#5e35b1,color:#311b92
    classDef gw fill:#f3e5f5,stroke:#7b1fa2,color:#4a148c
    classDef data fill:#e8eaf6,stroke:#3949ab,color:#1a237e
    classDef ext fill:#fff3e0,stroke:#ef6c00,color:#4e342e
    class UI ui
    class API,ORCH,GUARD,TEL,CX,SN,AP,ST,ED svc
    class GW gw
    class MEM data
    class QOAI,QANT,QMED,OFF ext
```

**Design notes.**
- **Provider abstraction:** modules call the Gateway's capability methods only — they
  never import a vendor SDK. Provider order is env-configurable per capability
  (`QWENFINITY_ORDER_CHAT`, `QWENFINITY_ORDER_EMBED`, …).
- **Canonical embeddings:** every vector is resized + L2-normalized to 512-d so the
  Cortex store never mixes provider dimensions.
- **Never crashes:** the offline engine is always appended to every provider chain.

---

## 5. Key request flows

### 5.1 Gateway capability call with ordered failover

```mermaid
sequenceDiagram
    participant M as Organ e.g. Senate
    participant G as QWENFINITY Gateway
    participant D1 as Qwen Cloud OpenAI-compat
    participant D2 as Qwen Cloud Anthropic-compat
    participant K as Offline engine
    participant T as Telemetry

    M->>G: reason(messages)
    G->>D1: qwen-plus attempt 1
    D1-->>G: timeout or error
    G->>T: record provider=dashscope_openai ok=false fallback=true
    G->>D2: qwen3-max attempt 2
    D2-->>G: completion
    G->>T: record provider=dashscope_anthropic ok=true
    G-->>M: ChatResult text provider model usage latency
```

If every network provider fails, the Gateway returns the offline engine's
deterministic result — the call still succeeds.

### 5.2 Autopilot human-in-the-loop (resumable coroutine)

```mermaid
sequenceDiagram
    participant U as Operator
    participant E as Autopilot engine
    participant W as Workflow coroutine
    participant G as QWENFINITY Gateway

    U->>E: POST /api/autopilot/start invoice email
    E->>W: create task
    W->>G: extract fields via Qwen vision + moderate
    W-->>E: request_human approve payment awaits Future
    E-->>U: status paused checkpoint
    Note over W: coroutine suspended, state parked in run registry
    U->>E: POST /api/autopilot/resume approve
    E->>W: Future.set_result approve
    W->>G: tool ledger_post
    W->>G: write outcome to Cortex
    W-->>E: result paid
    E-->>U: status completed audit trail
```

The workflow is a **live coroutine** that suspends on an `asyncio.Future` and resumes
across two HTTP requests on a single uvicorn loop — genuine pause/resume, not a re-run.

---

## 6. Data model

Cortex is the shared memory fabric. It stores memory items with a canonical embedding
and importance/retention metadata used for recall ranking and decay forgetting.

```mermaid
erDiagram
    MEMORY_ITEM {
        string id PK
        string text "memory content"
        string scope "org or team:x or user:y"
        string kind "fact preference event decision insight"
        float importance "0..1 pinned if >= 0.8"
        string source "module that wrote it"
        float created_ts
        float last_access_ts
        int access_count
        text embedding "canonical 512-d vector, JSON"
    }
    TELEMETRY_EVENT {
        string id PK
        string capability "chat reason vision embed image video tts moderate"
        string provider "dashscope_openai dashscope_anthropic mock"
        string model "qwen-plus qwen3-max text-embedding-v3 ..."
        string module "which organ made the call"
        float latency_ms
        boolean ok
        boolean fallback
        string usage "JSON token usage"
    }
    AUTOPILOT_RUN {
        string run_id PK
        string workflow "invoice alert resume inquiry"
        string status "running paused completed"
        text audit "JSON ordered step log"
    }
    MEMORY_ITEM ||--o{ TELEMETRY_EVENT : "recall/write emits"
    AUTOPILOT_RUN ||--o{ MEMORY_ITEM : "writes outcome to"
```

- **Recall score** = `0.62·cosine + 0.18·importance + 0.12·retention + 0.08·frequency`.
- **Retention(t)** = `0.5·importance + 0.5·(0.5^(age/half_life)) + reinforcement`,
  `half_life = 14 days`; items with `importance ≥ 0.8` are never auto-forgotten.
- **Consolidation** summarizes clusters of low-value memories into one insight via the
  Qwen plane.

---

## 7. Technology stack

| Layer | Choice | Rationale |
|---|---|---|
| Language | Python 3.12 | Async-first, typed |
| API / server | FastAPI + Uvicorn | Async, typed, mounts every organ router |
| Model plane | Qwen Cloud / DashScope — OpenAI-compat + Anthropic-compat + native REST | Dual-protocol resilience on one provider |
| Chat / reason | `qwen-plus`, `qwen3-max` | General + high-end reasoning |
| Vision / OCR | `qwen-vl-plus` / `qwen-vl-max` | Document + invoice/résumé intake |
| Embeddings | `text-embedding-v3` (512-d) | Powers Cortex recall |
| Media | `wan2.6-t2i`, `happyhorse-1.1-t2v`, `cosyvoice-v3-plus` | Studio image / video / voice |
| Memory store | NumPy cosine store, JSON-persisted | Portable, no external DB |
| Frontend | Buildless SPA — Tailwind CDN + vanilla JS + Chart.js | Zero build, runs anywhere |
| Media assembly | ffmpeg + Pillow | Burns captions, muxes audio, renders MP4 offline |
| Deploy | Alibaba Cloud ECS + OSS + Function Compute | Backend runs on Alibaba Cloud |

---

## 8. API endpoints

All under `/api`. Full interactive schema at `/docs` (FastAPI OpenAPI).

**Platform / gateway**
- `GET /api/health` — gateway + provider health
- `GET /api/telemetry` — recent calls + summary (provider, model, latency, tokens)
- `GET /api/config` — masked runtime config
- `GET /api/proof/alibaba-cloud` — **Alibaba Cloud proof**: enumerates the DashScope services/APIs the backend invokes
- `POST /api/chat` — direct Qwen chat/reason playground

**Raiden orchestrator** — `GET /api/orchestrator/catalog` · `POST /api/orchestrator/plan` · `POST /api/orchestrator/run`

**Cortex (MemoryAgent)** — `POST /api/cortex/remember` · `POST /api/cortex/recall` · `POST /api/cortex/recall_budgeted` · `GET /api/cortex/contradictions` · `POST /api/cortex/forget` · `POST /api/cortex/consolidate` · `GET /api/cortex/stats`

**Senate (Agent Society)** — `GET /api/senate/roles` · `POST /api/senate/deliberate` · `POST /api/senate/negotiate`

**Autopilot (Autopilot Agent)** — `GET /api/autopilot/workflows` · `GET /api/autopilot/runs` · `POST /api/autopilot/start` · `POST /api/autopilot/resume`

**Studio (AI Showrunner)** — `POST /api/studio/produce` · `POST /api/studio/reel` · `GET /api/studio/reel/{id}/manifest`

**Edge (EdgeAgent)** — `GET /api/edge/devices` · `POST /api/edge/perceive` · `POST /api/edge/sweep` · `POST /api/edge/sync`

**Guardian** — `GET /api/guardian/governor` · `POST /api/guardian/check`

---

## 9. Deployment architecture on Alibaba Cloud

```mermaid
graph TD
    NET["🌐 Internet"] -->|HTTPS| SLB["⚖️ Server Load Balancer"]
    SLB --> ECS["🖥️ ECS · Ubuntu 22.04<br/>uvicorn qwenfinity.api.app · systemd"]
    ECS -->|HTTPS| DS(("☁️ DashScope · Model Studio<br/>qwen-plus · qwen3-max · text-embedding-v3<br/>Wan · HappyHorse · CosyVoice"))
    ECS -->|media + snapshots| OSS[("📦 OSS · Object Storage")]
    ECS -.->|async render jobs| FC["⚡ Function Compute"]
    FC --> DS

    classDef net fill:#eceff1,stroke:#546e7a,color:#263238
    classDef comp fill:#ede7f6,stroke:#5e35b1,color:#311b92
    classDef ext fill:#fff3e0,stroke:#ef6c00,color:#4e342e
    classDef data fill:#e8eaf6,stroke:#3949ab,color:#1a237e
    class NET,SLB net
    class ECS,FC comp
    class DS ext
    class OSS data
```

- **ECS** runs the uvicorn control plane as a systemd service on port 8000 (443 behind SLB).
- All inference goes to **Alibaba Cloud DashScope** (Singapore, `dashscope-intl`).
- **OSS** stores rendered Studio media and memory snapshots.
- **Function Compute** optionally offloads long-running video renders; the control
  plane polls the DashScope async task queue.
- **Proof of Alibaba Cloud usage** lives in `qwenfinity/gateway/alibaba_cloud.py` (direct
  DashScope REST calls) and is surfaced live at `GET /api/proof/alibaba-cloud`.

---

## 10. Document metadata

| Field | Value |
|---|---|
| Document | QWENFINITY Architecture Brief |
| System | QWENFINITY — Autonomous Enterprise Nervous System on Qwen Cloud |
| Model plane | Qwen Cloud / Alibaba Cloud DashScope (no other inference provider) |
| Diagrams | System context · Container · 2× Sequence · ER · Deployment (Mermaid `graph TD`) |
| License | Apache-2.0 |
