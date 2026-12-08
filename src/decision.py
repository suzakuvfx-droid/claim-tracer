"""Rubric decision: the recommendation is taken from a fixed rubric applied to the finished dossier.

One short request without tools reads the dossier (not the paper) and names the central claims and the first rubric
criterion that holds. The code then derives the decision from that criterion and caps the confidence by how many
central claims were actually recomputed, so the verdict always follows the same rules and can be audited.
The investigating agent's own recommendation is kept next to it (agent_recommendation).
"""
from __future__ import annotations

from .prompts import (
    CONFIDENCE,
    DECISION_CRITERIA,
    DECISION_SCHEMA,
    DECISION_SYSTEM,
    decision_message,
)

RECOMPUTED = ("Verified", "Contradicted")


def _criterion(v) -> str | None:
    """The rubric criterion named by the model; loose wording ('major revision') maps to the first one it starts."""
    text = str(v or "").strip().lower()
    if not text:
        return None
    for c in DECISION_CRITERIA:
        if text == c.lower():
            return c
    for c in DECISION_CRITERIA:
        decision = c.split(":", 1)[0].lower()
        if text == decision or text.startswith((decision + ":", decision + " ")):
            return c
    return None


def _confidence_cap(central: list[str], d: dict) -> str:
    status = {e["claim_id"]: e["reproduction"] for e in d.get("evidence_check", [])}
    recomputed = sum(status.get(c) in RECOMPUTED for c in central)
    if recomputed == 0:
        return "Low"
    return "High" if recomputed == len(central) else "Medium"


def apply_decision(d: dict, raw) -> bool:
    """Put the rubric decision in d['recommendation'] (in place). False, and d unchanged, if raw names no criterion."""
    if not isinstance(raw, dict):
        return False
    criterion = _criterion(raw.get("criterion"))
    if criterion is None:
        return False
    ids = [c["id"] for c in d.get("main_claims", [])]
    central = [str(c) for c in raw.get("central_claims") or [] if str(c) in ids]
    central = list(dict.fromkeys(central)) or ids  # unknown or missing ids: every claim counts as central
    cap = _confidence_cap(central, d)
    asked = raw.get("confidence") if raw.get("confidence") in CONFIDENCE else cap
    confidence = min(asked, cap, key=CONFIDENCE.index)
    agent = d.get("recommendation") or {}
    d["agent_recommendation"] = {k: agent.get(k) for k in ("decision", "confidence", "justification")}
    d["recommendation"] = {"decision": criterion.split(":", 1)[0], "confidence": confidence,
                           "justification": str(raw.get("justification") or ""), "criterion": criterion,
                           "central_claims": central, "method": "rubric"}
    return True


def decide(d: dict, agent, usage, language: str, max_tokens: int | None = None) -> bool:
    """One request without tools; True when the rubric decision was applied."""
    raw = agent.complete_json(DECISION_SYSTEM, decision_message(d, language), DECISION_SCHEMA, usage,
                              max_tokens=max_tokens)
    return apply_decision(d, raw)


def has_rubric_decision(d: dict) -> bool:
    return (d.get("recommendation") or {}).get("method") == "rubric"
