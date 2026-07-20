"""Pydantic request/response schemas for the QWENFINITY API."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field


# ------------------------------- Cortex -------------------------------- #
class RememberRequest(BaseModel):
    text: str
    scope: str = "org"
    kind: str = "fact"
    importance: float = Field(0.5, ge=0.0, le=1.0)
    source: str = "api"
    metadata: Optional[Dict[str, Any]] = None


class RecallRequest(BaseModel):
    query: str
    scopes: Optional[List[str]] = None
    top_k: int = Field(5, ge=1, le=25)
    kinds: Optional[List[str]] = None


class RecallBudgetedRequest(BaseModel):
    query: str
    token_budget: int = Field(200, ge=20, le=4000)
    scopes: Optional[List[str]] = None


class ForgetRequest(BaseModel):
    horizon_hours: float = 0.0
    dry_run: bool = True


class ConsolidateRequest(BaseModel):
    scope: str = "org"
    max_items: int = Field(8, ge=2, le=20)


# ------------------------------- Senate -------------------------------- #
class DeliberateRequest(BaseModel):
    topic: str
    context: str = ""
    rounds: int = Field(2, ge=1, le=4)
    roles: Optional[List[str]] = None
    scope: str = "org"
    ground_with_memory: bool = True


class Party(BaseModel):
    name: str
    objective: str


class NegotiateRequest(BaseModel):
    topic: str = ""
    preset: Optional[str] = None
    party_a: Optional[Party] = None
    party_b: Optional[Party] = None
    rounds: int = Field(3, ge=1, le=5)
    scope: str = "org"


# ----------------------------- Autopilot ------------------------------- #
class AutopilotStartRequest(BaseModel):
    workflow: str
    inputs: Dict[str, Any] = Field(default_factory=dict)


class AutopilotResumeRequest(BaseModel):
    run_id: str
    decision: Dict[str, Any] = Field(default_factory=lambda: {"decision": "approve"})


# ------------------------------- Studio -------------------------------- #
class StudioRequest(BaseModel):
    brief: str
    scenes: int = Field(3, ge=1, le=6)
    tone: str = "cinematic, hopeful"
    budget_tokens: int = Field(12000, ge=1500, le=200000)
    with_video: bool = True
    with_narration: bool = True


class ReelRequest(BaseModel):
    """Autonomous short-form video (reel) production request."""

    topic: str = Field(..., min_length=3, max_length=400)
    script: Optional[str] = Field(None, max_length=3000)
    aspect: str = Field("9:16", pattern="^(9:16|16:9|1:1)$")
    voice: str = "longxiaochun"
    language: str = "en"
    max_segments: int = Field(5, ge=2, le=8)
    budget_chars: int = Field(900, ge=200, le=2500)
    footage_source: str = Field("auto", pattern="^(auto|qwen-image|stock|rendered)$")
    with_bgm: bool = False
    ken_burns: bool = True
    fps: int = Field(24, ge=12, le=30)


# -------------------------------- Edge --------------------------------- #
class EdgePerceiveRequest(BaseModel):
    device_id: str
    observation: Dict[str, Any] = Field(default_factory=dict)
    link: Optional[str] = None


class EdgeRegisterRequest(BaseModel):
    name: str
    kind: str
    site: str = "site-A"
    modality: str = "text"


class EdgeLinkRequest(BaseModel):
    device_id: str
    link: str


# ------------------------------ Gateway -------------------------------- #
class ChatRequest(BaseModel):
    prompt: str
    system: str = ""
    reason: bool = False


# ---------------------------- Orchestrator ----------------------------- #
class OrchestrateRequest(BaseModel):
    goal: str = Field(..., min_length=3, max_length=600)
