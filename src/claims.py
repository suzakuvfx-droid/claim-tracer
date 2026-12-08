"""Extract the paper's findings (verifiable claims)."""
from __future__ import annotations

import re

from .config import Config
from .parse import split_sentences
from .schema import Chunk, Claim

# Signals that a sentence reports a finding rather than background/method.
FINDING_CUES = [
    r"\bwe (?:found|find|show|showed|demonstrate|demonstrated|observe|observed|report|conclude)\b",
    r"\b(?:results?|data|analysis|findings?) (?:show|showed|indicate|indicated|suggest|suggested|reveal|revealed|demonstrate)",
    r"\bsignificant(?:ly)?\b", r"\b(?:increased?|decreased?|reduced?|improved?|outperform(?:s|ed)?|lower|higher)\b",
    r"\bassociated with\b", r"\bcorrelat(?:ed|ion)\b", r"\bp\s*[<=>]\s*0?\.\d+", r"\d+(?:\.\d+)?\s*%",
    r"\b(?:odds|hazard|risk) ratio\b", r"\b95%\s*CI\b", r"\bno (?:significant )?(?:difference|effect|association)\b",
    r"\b(?:accuracy|f1|auc|precision|recall)\b",
]
HEDGE_OUT = [r"\bwe (?:propose|aim|hypothes)", r"\bin this (?:paper|study|work), we\b(?!.*(?:found|show))", r"\bprevious(?:ly)? (?:studies|work)\b", r"\bfuture work\b"]

_cue_res = [re.compile(c, re.IGNORECASE) for c in FINDING_CUES]
_hedge_res = [re.compile(c, re.IGNORECASE) for c in HEDGE_OUT]

SECTION_WEIGHT = {"abstract": 1.5, "results": 1.3, "conclusion": 1.2, "discussion": 1.0}


def score_sentence(sent: str, section: str) -> float:
    if len(sent) < 30 or len(sent) > 600:
        return 0.0
    hits = sum(1 for r in _cue_res if r.search(sent))
    if hits == 0:
        return 0.0
    if any(r.search(sent) for r in _hedge_res):
        hits -= 1.5
    return max(0.0, hits) * SECTION_WEIGHT.get(section, 0.6)


def extract_claims_heuristic(chunks: list[Chunk], cfg: Config) -> list[Claim]:
    allowed = set(cfg.claim_sections)
    candidates = []
    for ch in chunks:
        if allowed and ch.section not in allowed and ch.kind != "abstract":
            continue
        for sent in split_sentences(ch.text):
            s = score_sentence(sent, ch.section)
            if s > 0:
                candidates.append((s, sent, ch.chunk_id))
    candidates.sort(key=lambda x: -x[0])
    seen, claims = [], []
    for s, sent, cid in candidates:
        norm = _norm(sent)
        if any(_jaccard(norm, o) > 0.7 for o in seen):  # drop near-duplicates (abstract vs results)
            continue
        seen.append(norm)
        doc_id = cid.split("::")[0]
        claims.append(Claim(f"{doc_id}::c{len(claims)}", doc_id, sent, cid, round(s, 3)))
        if len(claims) >= cfg.max_claims_per_doc:
            break
    return claims


CLAIM_SYSTEM = (
    "You are a meticulous scientific reviewer. Extract the paper's key findings: atomic, verifiable "
    "statements of results (not background, not methods, not goals). Keep numbers, units, comparisons and "
    "conditions. Each claim must be self-contained (resolve pronouns)."
)


def extract_claims_llm(chunks: list[Chunk], cfg: Config) -> list[Claim]:
    from .llm import get_llm

    llm = get_llm(_cfg_key(cfg))
    allowed = set(cfg.claim_sections)
    picked = [c for c in chunks if c.section in allowed or c.kind == "abstract"] or chunks
    numbered = "\n".join(f"[{c.chunk_id}] ({c.section}) {c.text}" for c in picked)[:12000]
    user = (
        f"Paper excerpts:\n{numbered}\n\n"
        f"Return a JSON list (max {cfg.max_claims_per_doc}) of objects: "
        '{"claim": "...", "source_id": "<the [id] it came from>"}'
    )
    data = llm.chat_json(CLAIM_SYSTEM, user) or []
    if not isinstance(data, list) or not data:
        return extract_claims_heuristic(chunks, cfg)  # safe fallback
    doc_id = chunks[0].doc_id if chunks else "doc"
    claims = []
    for item in data[: cfg.max_claims_per_doc]:
        text = item.get("claim") if isinstance(item, dict) else str(item)
        if text:
            src = item.get("source_id") if isinstance(item, dict) else None
            claims.append(Claim(f"{doc_id}::c{len(claims)}", doc_id, text.strip(), src))
    return claims


def extract_claims(chunks: list[Chunk], cfg: Config) -> list[Claim]:
    if cfg.claim_extractor == "llm":
        return extract_claims_llm(chunks, cfg)
    return extract_claims_heuristic(chunks, cfg)


def _norm(s: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", s.lower()))


def _jaccard(a: set, b: set) -> float:
    return len(a & b) / max(1, len(a | b))


def _cfg_key(cfg: Config) -> str:
    import json
    from dataclasses import asdict

    return json.dumps({k: v for k, v in asdict(cfg).items() if k.startswith("llm_")})
