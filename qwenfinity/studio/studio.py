"""QWENFINITY Studio — autonomous short-drama showrunner (AI Showrunner track).

An Agent that owns the entire short-video creation pipeline end to end and
orchestrates the full Qwen multimodal stack behind one budget-aware director:

    brief  ->  script (Qwen3 text)
           ->  storyboard frames (Wan / qwen-image, one per scene)
           ->  video clips (HappyHorse t2v, per scene, assembled into a manifest)
           ->  narration voice-over (CosyVoice TTS)

The track rewards **narrative quality under a limited token budget**, so Studio
runs a `TokenBudget` planner: it estimates the cost of each stage, decides how
many scenes it can afford, spends the text budget on the script, then spends the
(cheaper-per-unit but capped) media budget on frames/clips/voice — and reports a
full budget ledger so the trade-offs are visible and defensible.
"""

from __future__ import annotations

import asyncio
import re
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from ..cortex import cortex
from ..gateway import gateway


# --------------------------------------------------------------------------- #
# Token / cost budgeting
# --------------------------------------------------------------------------- #
@dataclass
class TokenBudget:
    """Plans and tracks spend across the pipeline within a token allowance.

    Media units are converted to a *token-equivalent* so a single budget governs
    text and generative media together (the track's core constraint).
    """

    total_tokens: int = 12000
    spent_text: int = 0
    frames: int = 0
    clips: int = 0
    tts_chars: int = 0

    # token-equivalents (rough public-pricing-informed ratios; tunable via env)
    TOKENS_PER_FRAME: int = 500
    TOKENS_PER_CLIP: int = 1100
    TOKENS_PER_TTS_1K: int = 800

    def plan_scenes(self, requested: int) -> int:
        """Return how many scenes we can afford, reserving text + media budget."""
        # Reserve ~45% of budget for the script, the rest for media.
        media_budget = int(self.total_tokens * 0.55)
        per_scene = self.TOKENS_PER_FRAME + self.TOKENS_PER_CLIP
        affordable = max(1, media_budget // max(1, per_scene))
        return max(1, min(requested, affordable, 6))

    def media_tokens(self) -> int:
        return (
            self.frames * self.TOKENS_PER_FRAME
            + self.clips * self.TOKENS_PER_CLIP
            + (self.tts_chars // 1000 + 1) * self.TOKENS_PER_TTS_1K
        )

    def spent_total(self) -> int:
        return self.spent_text + self.media_tokens()

    def ledger(self) -> Dict[str, Any]:
        total = self.spent_total()
        return {
            "budget_tokens": self.total_tokens,
            "spent_text_tokens": self.spent_text,
            "media_token_equiv": self.media_tokens(),
            "spent_total_token_equiv": total,
            "remaining_token_equiv": self.total_tokens - total,
            "utilization_pct": round(100.0 * total / max(1, self.total_tokens), 1),
            "counts": {"frames": self.frames, "clips": self.clips, "tts_chars": self.tts_chars},
            "within_budget": total <= self.total_tokens,
        }


# --------------------------------------------------------------------------- #
# Fallback script synthesizer (offline / model-unavailable)
# --------------------------------------------------------------------------- #
def _fallback_script(brief: str, n_scenes: int, tone: str, title_hint: str) -> Dict[str, Any]:
    kw = [w for w in re.findall(r"[A-Za-z][A-Za-z0-9'-]{3,}", brief)][:6] or ["the signal"]
    subject = kw[0].capitalize()
    beats = ["Hook", "Rising tension", "Turn", "Crisis", "Resolution", "Button"]
    scenes = []
    for i in range(n_scenes):
        beat = beats[i % len(beats)]
        scenes.append({
            "index": i + 1,
            "beat": beat,
            "location": f"{subject} — {'INT.' if i % 2 == 0 else 'EXT.'} setting {i+1}",
            "action": f"{beat}: {subject} confronts '{brief[:60]}' as stakes escalate ({tone}).",
            "dialogue": f"CHARACTER: We can't ignore {kw[min(i, len(kw)-1)]} any longer.",
            "shot": ["wide establishing", "medium two-shot", "close-up", "over-the-shoulder", "tracking", "aerial"][i % 6],
            "narration": f"Scene {i+1}: {subject} and the weight of {kw[-1]}.",
        })
    return {
        "title": title_hint or f"{subject}: A Short Drama",
        "logline": f"A {tone} short about {brief[:80]}.",
        "scenes": scenes,
    }


# --------------------------------------------------------------------------- #
# Studio engine
# --------------------------------------------------------------------------- #
class Studio:
    async def writers_room(self, brief: str, tone: str) -> Dict[str, Any]:
        """A small society of creative agents shapes a treatment before scripting.

        Deepens narrative quality (AI Showrunner: 'narrative ability and multimodal
        orchestration') by having a Showrunner, Screenwriter and Cinematographer
        collaborate, then synthesizing their notes into a treatment that steers the
        script, storyboard and shots.
        """
        roles = {
            "Showrunner": "Own the premise and emotional core. Give a one-line logline and the theme.",
            "Screenwriter": "Define the 3-beat narrative arc (setup, turn, payoff) in one line each.",
            "Cinematographer": "Define the visual language: palette, lensing, and one signature shot.",
        }

        async def _contrib(role: str, brief: str) -> Dict[str, Any]:
            res = await gateway.chat_text(
                f"Brief: {brief}\nTone: {tone}\nAs the {role}, give your contribution in 1-2 tight sentences.",
                system=f"You are the {role} in a writers' room. {roles[role]}",
                module="studio", max_tokens=160,
            )
            return {"role": role, "note": res.text.strip()[:280], "provider": res.provider, "model": res.model}

        contributors = await asyncio.gather(*[_contrib(r, brief) for r in roles])
        notes = "\n".join(f"{c['role']}: {c['note']}" for c in contributors)
        syn = await gateway.chat_json(
            [{"role": "system", "content": "You are the story editor. Merge the room into one treatment."},
             {"role": "user", "content": f"Brief: {brief}\nRoom notes:\n{notes}\n\n"
              'Return JSON {"logline": str, "arc": [str,str,str], "visual_language": str}'}],
            fallback=lambda: {
                "logline": f"A {tone} story about {brief[:60]}.",
                "arc": ["Setup: the status quo", "Turn: the disruption", "Payoff: the resolution"],
                "visual_language": "Restrained palette, purposeful camera, one hero shot.",
            },
            module="studio", max_tokens=300,
        )
        treatment = syn[0] if isinstance(syn, tuple) else syn
        if not isinstance(treatment, dict):
            treatment = {"logline": brief[:80], "arc": [], "visual_language": ""}
        return {"contributors": contributors, "treatment": treatment}

    async def produce(
        self,
        brief: str,
        *,
        scenes: int = 3,
        tone: str = "cinematic, hopeful",
        budget_tokens: int = 12000,
        with_video: bool = True,
        with_narration: bool = True,
        with_writers_room: bool = True,
        remember: bool = True,
    ) -> Dict[str, Any]:
        t0 = time.perf_counter()
        budget = TokenBudget(total_tokens=int(budget_tokens))
        planned = budget.plan_scenes(int(scenes))

        stages: List[Dict[str, Any]] = []

        # 0) WRITERS' ROOM (optional treatment) ------------------------------ #
        room: Dict[str, Any] = {}
        treatment_hint = ""
        if with_writers_room:
            room = await self.writers_room(brief, tone)
            t = room.get("treatment", {})
            treatment_hint = (
                f"\nTreatment to honor — logline: {t.get('logline','')}; "
                f"arc: {t.get('arc', [])}; visual language: {t.get('visual_language','')}."
            )
            budget.spent_text += 400
            stages.append({"stage": "writers_room", "provider": room["contributors"][0]["provider"] if room.get("contributors") else "studio",
                           "model": room["contributors"][0]["model"] if room.get("contributors") else "",
                           "contributors": len(room.get("contributors", []))})

        # 1) SCRIPT ---------------------------------------------------------- #
        script_prompt = (
            f"Write a short drama script from this brief: '{brief}'.{treatment_hint}\n"
            f"Tone: {tone}. Exactly {planned} scenes. Keep it tight and vivid.\n"
            "Return JSON {\"title\":str,\"logline\":str,\"scenes\":["
            "{\"index\":number,\"beat\":str,\"location\":str,\"action\":str,"
            "\"dialogue\":str,\"shot\":str,\"narration\":str}]}"
        )
        script, sres = await gateway.chat_json(
            [
                {"role": "system", "content": "You are an award-winning showrunner and screenwriter."},
                {"role": "user", "content": script_prompt},
            ],
            fallback=lambda: _fallback_script(brief, planned, tone, ""),
            module="studio",
            use_reasoning=True,
            max_tokens=min(1600, budget.total_tokens // 6),
        )
        if not isinstance(script, dict) or "scenes" not in script:
            script = _fallback_script(brief, planned, tone, "")
        script["scenes"] = script.get("scenes", [])[:planned] or _fallback_script(brief, planned, tone, "")["scenes"]
        budget.spent_text += sres.usage.get("total_tokens", 0) or (len(script_prompt) // 4 + 300)
        stages.append({"stage": "script", "provider": sres.provider, "model": sres.model,
                       "scenes": len(script["scenes"])})

        scene_list = script["scenes"]

        # 2) STORYBOARD (one frame per scene) -------------------------------- #
        async def _frame(scene: Dict[str, Any]) -> Dict[str, Any]:
            prompt = f"{scene.get('shot','wide')} — {scene.get('location','')} — {scene.get('action','')[:100]} ({tone})"
            img = await gateway.image(prompt, module="studio", label="STORYBOARD")
            return {
                "index": scene.get("index"),
                "prompt": prompt,
                "image": img.images[0] if img.images else {},
                "provider": img.provider,
                "model": img.model,
            }

        frames = await asyncio.gather(*[_frame(s) for s in scene_list])
        budget.frames = len(frames)
        stages.append({"stage": "storyboard", "provider": frames[0]["provider"] if frames else "mock",
                       "model": frames[0]["model"] if frames else "", "frames": len(frames)})

        # 3) VIDEO (per-scene clips -> assembled manifest) ------------------- #
        video: Dict[str, Any] = {}
        if with_video:
            scene_descs = [f"{s.get('shot','')}: {s.get('action','')[:80]}" for s in scene_list]
            vres = await gateway.video(
                f"{script.get('title','Short')} — {script.get('logline','')}",
                module="studio",
                scenes=scene_descs,
                seconds=max(4, len(scene_list) * 4),
                resolution="1280x720",
            )
            budget.clips = len(scene_list)
            video = {
                "provider": vres.provider,
                "model": vres.model,
                "status": vres.status,
                "url": vres.url,
                "manifest": vres.manifest,
            }
            stages.append({"stage": "video", "provider": vres.provider, "model": vres.model,
                           "clips": budget.clips})

        # 4) NARRATION (voice-over) ------------------------------------------ #
        narration: Dict[str, Any] = {}
        if with_narration:
            vo_text = " ".join(s.get("narration", s.get("action", "")) for s in scene_list)[:600]
            ares = await gateway.tts(vo_text, module="studio", voice="longxiaochun")
            budget.tts_chars = len(vo_text)
            narration = {
                "provider": ares.provider,
                "model": ares.model,
                "audio_b64": ares.audio_b64,
                "mime": ares.mime,
                "duration_s": ares.duration_s,
                "text": vo_text,
            }
            stages.append({"stage": "narration", "provider": ares.provider, "model": ares.model,
                           "chars": budget.tts_chars})

        # 5) Remember the production for cross-project continuity ------------- #
        if remember:
            try:
                await cortex.remember(
                    f"Studio produced '{script.get('title','Short')}' ({len(scene_list)} scenes) from brief: {brief[:80]}.",
                    scope="team:studio", kind="event", importance=0.5, source="studio",
                )
            except Exception:
                pass

        return {
            "id": "prod-" + str(uuid.uuid4())[:8],
            "brief": brief,
            "tone": tone,
            "requested_scenes": scenes,
            "planned_scenes": planned,
            "writers_room": room,
            "script": script,
            "storyboard": frames,
            "video": video,
            "narration": narration,
            "stages": stages,
            "budget": budget.ledger(),
            "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 1),
        }

    def sample_briefs(self) -> List[Dict[str, str]]:
        return [
            {"title": "Onboarding micro-drama", "brief": "A new engineer's first day saving a production outage with the team's help.", "tone": "warm, energetic"},
            {"title": "Product launch teaser", "brief": "A city wakes up to an AI that quietly fixes everyone's morning commute.", "tone": "cinematic, optimistic"},
            {"title": "Security awareness", "brief": "An employee nearly falls for a phishing email but the AI copilot intervenes.", "tone": "tense, then reassuring"},
        ]


studio = Studio()
