"""Find the evidence chunks for each claim: BM25 (+ optional dense embeddings) fused with RRF, optional rerank."""
from __future__ import annotations

import math
import re
from collections import Counter

from .config import Config
from .schema import Chunk, Claim, EvidenceHit

STOPWORDS = {
    "a", "an", "the", "of", "in", "on", "for", "to", "and", "or", "with", "by", "from", "at", "as", "is", "are",
    "was", "were", "be", "been", "being", "this", "that", "these", "those", "it", "its", "we", "our", "us", "they",
    "their", "which", "who", "whom", "than", "then", "there", "here", "also", "not", "no", "but", "into", "over",
    "under", "between", "among", "via", "using", "used", "use", "study", "studies", "paper", "show", "showed",
    "shown", "results", "result",
}


SUMMARY_SECTIONS = {"abstract", "introduction", "discussion", "conclusion", "body"}


def tokenize(text: str) -> list[str]:
    toks = re.findall(r"[a-z0-9]+(?:\.[0-9]+)?", text.lower())
    return [_stem(t) for t in toks if t not in STOPWORDS and len(t) > 1]


def _stem(t: str) -> str:
    for suf in ("ations", "ation", "ingly", "ing", "edly", "ed", "ies", "es", "ly", "s"):
        if len(t) > len(suf) + 3 and t.endswith(suf):
            return t[: -len(suf)]
    return t


class BM25:
    def __init__(self, docs: list[list[str]], k1: float = 1.5, b: float = 0.75):
        self.k1, self.b = k1, b
        self.docs = docs
        self.avgdl = sum(map(len, docs)) / max(1, len(docs))
        df = Counter(t for d in docs for t in set(d))
        n = len(docs)
        self.idf = {t: math.log(1 + (n - f + 0.5) / (f + 0.5)) for t, f in df.items()}
        self.tfs = [Counter(d) for d in docs]

    def scores(self, query: list[str]) -> list[float]:
        out = []
        for tf, d in zip(self.tfs, self.docs):
            s, dl = 0.0, len(d)
            for q in query:
                if q in tf:
                    f = tf[q]
                    s += self.idf[q] * f * (self.k1 + 1) / (f + self.k1 * (1 - self.b + self.b * dl / self.avgdl))
            out.append(s)
        return out


def rrf(rankings: list[list[int]], k: int = 60) -> dict[int, float]:
    fused: dict[int, float] = {}
    for ranking in rankings:
        for rank, idx in enumerate(ranking):
            fused[idx] = fused.get(idx, 0.0) + 1.0 / (k + rank + 1)
    return fused


_model_cache: dict[str, object] = {}


def _dense_model(name: str):
    if name not in _model_cache:
        from sentence_transformers import SentenceTransformer

        from .models import resolve

        _model_cache[name] = SentenceTransformer(resolve(name))
    return _model_cache[name]


def _reranker(name: str):
    key = "rerank::" + name
    if key not in _model_cache:
        from sentence_transformers import CrossEncoder

        from .models import resolve

        _model_cache[key] = CrossEncoder(resolve(name))
    return _model_cache[key]


class Retriever:
    def __init__(self, chunks: list[Chunk], cfg: Config):
        self.chunks = chunks
        self.cfg = cfg
        self.bm25 = BM25([tokenize(c.text) for c in chunks])
        self.emb = None
        if cfg.use_dense and chunks:
            model = _dense_model(cfg.dense_model)
            self.emb = model.encode([c.text for c in chunks], normalize_embeddings=True, batch_size=32)

    def search(self, claim: Claim) -> list[EvidenceHit]:
        if not self.chunks:
            return []
        cfg = self.cfg
        bm = self.bm25.scores(tokenize(claim.text))
        rankings = [sorted(range(len(bm)), key=lambda i: -bm[i])]
        if self.emb is not None:
            q = _dense_model(cfg.dense_model).encode([_query_prefix(cfg.dense_model) + claim.text], normalize_embeddings=True)[0]
            sims = self.emb @ q
            rankings.append(sorted(range(len(sims)), key=lambda i: -float(sims[i])))
        fused = rrf(rankings)
        order = sorted(fused, key=lambda i: -fused[i])
        if cfg.exclude_source_chunk and claim.source_chunk_id:
            # Summary-type sections only restate findings; the real evidence lives elsewhere (results, tables).
            # A claim taken from Results IS backed by its own paragraph, so keep it there.
            src = next((c for c in self.chunks if c.chunk_id == claim.source_chunk_id), None)
            if src is not None and src.section in SUMMARY_SECTIONS:
                order = [i for i in order if self.chunks[i].chunk_id != claim.source_chunk_id]
        order = order[: cfg.candidate_k]
        scores = {i: fused[i] for i in order}
        if cfg.use_reranker and order:
            ce = _reranker(cfg.reranker_model)
            ce_scores = ce.predict([(claim.text, self.chunks[i].text) for i in order])
            scores = {i: float(s) for i, s in zip(order, ce_scores)}
            order = sorted(order, key=lambda i: -scores[i])
        return [
            EvidenceHit(self.chunks[i].chunk_id, round(scores[i], 5), self.chunks[i].text, self.chunks[i].section)
            for i in order[: max(cfg.top_k, cfg.verify_k)]  # judge reads more; pipeline cites top_k
        ]


def _query_prefix(model_name: str) -> str:
    name = model_name.lower()
    if "bge" in name:
        return "Represent this sentence for searching relevant passages: "
    if "e5" in name:
        return "query: "
    return ""
