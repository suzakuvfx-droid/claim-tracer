"""Decide whether the retrieved evidence SUPPORTS, CONTRADICTS, or is NOT_ENOUGH_INFO for a claim."""
from __future__ import annotations

import re

from .config import Config
from .retrieve import tokenize
from .schema import Claim, EvidenceHit, Verdict

NEG_RE = re.compile(r"\b(?:no|not|never|neither|nor|without|fail(?:ed|s)? to|did not|does not|was not|were not|cannot|unchanged|insignificant|non-?significant)\b", re.IGNORECASE)
UP_RE = re.compile(r"\b(?:increase[ds]?|higher|improve[ds]?|greater|more|elevated|outperform(?:s|ed)?|enhance[ds]?)\b", re.IGNORECASE)
DOWN_RE = re.compile(r"\b(?:decrease[ds]?|lower|reduce[ds]?|less|fewer|declined?|worse|underperform(?:s|ed)?)\b", re.IGNORECASE)
NUM_RE = re.compile(r"\d+(?:\.\d+)?")


def _direction(text: str) -> int:
    return (1 if UP_RE.search(text) else 0) - (1 if DOWN_RE.search(text) else 0)


def verify_heuristic(claim: Claim, hits: list[EvidenceHit], idf: dict[str, float] | None = None) -> Verdict:
    """Cheap, transparent baseline. Compares the claim with the single best-matching evidence SENTENCE:
    IDF-weighted coverage (rare words like 'blood pressure' matter more) + numbers + negation/direction."""
    from .parse import split_sentences

    if not hits:
        return Verdict(claim.claim_id, "NOT_ENOUGH_INFO", 0.5, [], "no evidence retrieved")
    idf = idf or {}
    unseen = max(idf.values(), default=1.0) * 1.5  # words absent from the paper weigh the most
    ctoks = set(tokenize(claim.text))
    total = sum(idf.get(t, unseen) for t in ctoks) or 1.0
    cnums = set(NUM_RE.findall(claim.text))

    best = (-1.0, None, None)  # (coverage, sentence, hit)
    for h in hits:
        for sent in split_sentences(h.text) or [h.text]:
            cov = sum(idf.get(t, unseen) for t in ctoks & set(tokenize(sent))) / total
            if cov > best[0]:
                best = (cov, sent, h)
    cov, sent, hit = best
    ordered = [hit] + [h for h in hits if h is not hit]

    if cov < 0.45:
        return Verdict(claim.claim_id, "NOT_ENOUGH_INFO", round(min(0.9, 1 - cov), 3), ordered, f"coverage={cov:.2f}")
    neg_conflict = bool(NEG_RE.search(claim.text)) != bool(NEG_RE.search(sent))
    d_c, d_e = _direction(claim.text), _direction(sent)
    dir_conflict = bool(d_c and d_e and d_c != d_e)
    num_ratio = len(cnums & set(NUM_RE.findall(sent))) / len(cnums) if cnums else 1.0
    # Only a conflict when NONE of the claim's numbers appear but the evidence reports its own numbers.
    num_conflict = bool(cnums) and num_ratio == 0 and bool(NUM_RE.search(sent))
    if neg_conflict or dir_conflict or num_conflict:
        why = ", ".join(n for n, f in (("negation", neg_conflict), ("direction", dir_conflict), ("numbers", num_conflict)) if f)
        return Verdict(claim.claim_id, "CONTRADICTS", round(min(0.9, 0.4 + cov / 2), 3), ordered, f"{why} mismatch: {sent}")
    if cov >= 0.6:
        return Verdict(claim.claim_id, "SUPPORTS", round(min(0.95, 0.3 + cov * 0.65 + 0.05 * num_ratio), 3), ordered, f"matches: {sent}")
    return Verdict(claim.claim_id, "NOT_ENOUGH_INFO", round(1 - cov, 3), ordered, f"coverage={cov:.2f}")


_nli_cache: dict = {}


def verify_nli(claim: Claim, hits: list[EvidenceHit], cfg: Config) -> Verdict:
    """DeBERTa NLI: premise = evidence, hypothesis = claim. Aggregate: strongest entail vs contradict."""
    if not hits:
        return Verdict(claim.claim_id, "NOT_ENOUGH_INFO", 0.5, [], "no evidence retrieved")
    if cfg.nli_model not in _nli_cache:
        from transformers import pipeline

        try:
            import torch

            device = 0 if torch.cuda.is_available() else -1
        except ImportError:
            device = -1
        from .models import resolve

        _nli_cache[cfg.nli_model] = pipeline(
            "text-classification", model=resolve(cfg.nli_model), top_k=None, truncation=True, max_length=512, device=device
        )
    clf = _nli_cache[cfg.nli_model]
    pairs = [{"text": h.text, "text_pair": claim.text} for h in hits]
    if cfg.nli_joint and len(hits) > 1:
        # Evidence is often split across sentences: also judge all retrieved passages together.
        pairs.append({"text": " ".join(h.text for h in hits), "text_pair": claim.text})
    outs = clf(pairs)
    if outs and isinstance(outs[0], dict):  # single-input shape
        outs = [outs]
    best_ent, best_con, per_hit = 0.0, 0.0, []
    for i, out in enumerate(outs):
        probs = {o["label"].lower(): o["score"] for o in out}
        ent = probs.get("entailment", 0.0)
        con = probs.get("contradiction", 0.0)
        if i < len(hits):
            per_hit.append((ent, con, hits[i]))
        best_ent, best_con = max(best_ent, ent), max(best_con, con)
    if best_ent >= cfg.nli_threshold and best_ent >= best_con:
        ordered = [h for _, _, h in sorted(per_hit, key=lambda x: -x[0])]  # most entailing first
        return Verdict(claim.claim_id, "SUPPORTS", round(best_ent, 3), ordered, "nli entailment")
    if best_con >= cfg.nli_threshold:
        ordered = [h for _, _, h in sorted(per_hit, key=lambda x: -x[1])]  # most contradicting first
        return Verdict(claim.claim_id, "CONTRADICTS", round(best_con, 3), ordered, "nli contradiction")
    # Neutral: NLI scores say little about relevance, so keep the retriever's (reranked) order.
    return Verdict(claim.claim_id, "NOT_ENOUGH_INFO", round(1 - max(best_ent, best_con), 3), list(hits), "nli neutral")


VERIFY_SYSTEM = (
    "You are a strict scientific fact-checker. Judge ONLY from the given evidence passages. "
    "SUPPORTS = evidence directly states or entails the claim (numbers must match). "
    "CONTRADICTS = evidence states the opposite or different numbers. "
    "NOT_ENOUGH_INFO = evidence is related but insufficient."
)


def normalize_label(raw) -> str | None:
    """Map LLM spellings (support, Supported, NEI, not enough info...) to our 3 labels."""
    if not isinstance(raw, str):
        return None
    s = raw.strip().upper().replace(" ", "_").replace("-", "_")
    if s.startswith("SUPPORT"):
        return "SUPPORTS"
    if s.startswith(("CONTRADICT", "REFUTE")):
        return "CONTRADICTS"
    if s in {"NEI", "NOT_ENOUGH_INFO", "NOT_ENOUGH_INFORMATION", "INSUFFICIENT", "NEUTRAL", "UNVERIFIABLE"} or s.startswith("NOT_ENOUGH"):
        return "NOT_ENOUGH_INFO"
    return None


def verify_llm(claim: Claim, hits: list[EvidenceHit], cfg: Config, idf: dict[str, float] | None = None) -> Verdict:
    from .claims import _cfg_key
    from .llm import get_llm

    if not hits:
        return Verdict(claim.claim_id, "NOT_ENOUGH_INFO", 0.5, [], "no evidence retrieved")
    llm = get_llm(_cfg_key(cfg))
    passages = "\n".join(f"[{h.chunk_id}] {h.text}" for h in hits)
    user = (
        f"Claim: {claim.text}\n\nEvidence:\n{passages}\n\n"
        'Return JSON: {"label": "SUPPORTS|CONTRADICTS|NOT_ENOUGH_INFO", "confidence": 0-1, '
        '"evidence_ids": ["ids that justify the label, most important first"], "rationale": "one sentence"}'
    )
    data = llm.chat_json(VERIFY_SYSTEM, user)
    label = normalize_label(data.get("label")) if isinstance(data, dict) else None
    if label is None:
        v = verify_heuristic(claim, hits, idf)  # safe fallback, marked so failures are visible
        v.rationale = "LLM_FALLBACK: " + v.rationale
        return v
    data["label"] = label
    by_id = {h.chunk_id: h for h in hits}
    cited = [by_id[i] for i in data.get("evidence_ids", []) if i in by_id]
    ordered = cited + [h for h in hits if h not in cited]
    try:
        conf = float(data.get("confidence", 0.5))
    except (TypeError, ValueError):
        conf = 0.5
    return Verdict(claim.claim_id, data["label"], round(conf, 3), ordered, str(data.get("rationale", "")))


def verify(claim: Claim, hits: list[EvidenceHit], cfg: Config, idf: dict[str, float] | None = None) -> Verdict:
    if cfg.verifier == "nli":
        return verify_nli(claim, hits, cfg)
    if cfg.verifier == "llm":
        return verify_llm(claim, hits, cfg, idf)
    return verify_heuristic(claim, hits, idf)
