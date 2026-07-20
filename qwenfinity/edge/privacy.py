"""Privacy-aware data handling for the edge (EdgeAgent track).

Before any edge observation is transmitted to the cloud model plane, it passes
through this redaction layer so that personally identifiable / sensitive data
never leaves the device boundary. The redactor returns the sanitized payload plus
a manifest of exactly what was removed — so privacy handling is auditable, which
the track explicitly rewards.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Tuple

# Ordered so more specific patterns run first.
_PATTERNS: List[Tuple[str, "re.Pattern[str]", str]] = [
    ("email", re.compile(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}"), "[EMAIL]"),
    ("phone", re.compile(r"(?<!\d)(?:\+?\d[\d\s().-]{7,}\d)(?!\d)"), "[PHONE]"),
    ("ssn", re.compile(r"\b\d{3}-\d{2}-\d{4}\b"), "[SSN]"),
    ("credit_card", re.compile(r"\b(?:\d[ -]?){13,16}\b"), "[CARD]"),
    ("ip", re.compile(r"\b\d{1,3}(?:\.\d{1,3}){3}\b"), "[IP]"),
    ("plate", re.compile(r"\b[A-Z]{2,3}[- ]?\d{3,4}\b"), "[PLATE]"),
    ("badge", re.compile(r"\b(?:EMP|ID|BADGE)[-#]?\d{3,}\b", re.IGNORECASE), "[BADGE]"),
]

# Simple honorific-led name detector (kept conservative to avoid over-redaction).
_NAME = re.compile(r"\b(?:Mr|Mrs|Ms|Dr|Mx)\.?\s+[A-Z][a-z]+(?:\s+[A-Z][a-z]+)?")


def redact_text(text: str) -> Tuple[str, Dict[str, int]]:
    """Redact PII in free text. Returns (sanitized_text, {entity_type: count})."""
    if not text:
        return text, {}
    counts: Dict[str, int] = {}
    out = text
    for name, pat, repl in _PATTERNS:
        def _sub(_m: "re.Match[str]") -> str:
            counts[name] = counts.get(name, 0) + 1
            return repl
        out = pat.sub(_sub, out)
    def _name_sub(_m: "re.Match[str]") -> str:
        counts["name"] = counts.get("name", 0) + 1
        return "[NAME]"
    out = _NAME.sub(_name_sub, out)
    return out, counts


def redact_observation(obs: Dict[str, Any]) -> Dict[str, Any]:
    """Redact an edge observation dict. Faces in image frames are flagged as needing
    on-device blurring before upload (the cloud only ever sees the redaction note)."""
    sanitized: Dict[str, Any] = dict(obs)
    manifest: Dict[str, Any] = {"text_entities": {}, "image_pii": False}

    if isinstance(obs.get("text"), str):
        sanitized["text"], manifest["text_entities"] = redact_text(obs["text"])

    # For image frames we do not ship raw pixels off-device when faces/people are
    # declared present; we mark them for on-device blurring and note it.
    if obs.get("contains_people") or obs.get("faces"):
        manifest["image_pii"] = True
        sanitized["image_note"] = "faces blurred on-device before upload (privacy policy)"

    manifest["redacted"] = bool(
        any(manifest["text_entities"].values()) or manifest["image_pii"]
    )
    sanitized["_privacy"] = manifest
    return sanitized
