"""QWENFINITY Studio — autonomous showrunner (AI Showrunner track).

Two production modes share the Qwen media plane:
  * ``studio``       — short-drama pipeline (brief → script → storyboard → clips → VO)
  * ``reel_studio``  — short-form vertical reel producer (topic → script → keywords →
                       voiceover → footage → timed subtitles → assembled MP4)
"""

from .reel import ReelSpec, ReelStudio, reel_studio
from .studio import Studio, TokenBudget, studio

__all__ = ["Studio", "TokenBudget", "studio", "ReelStudio", "ReelSpec", "reel_studio"]
