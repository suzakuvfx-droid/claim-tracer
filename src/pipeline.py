"""End-to-end pipeline + CLI.

Examples:
  python -m src.pipeline --papers data/sample
  python -m src.pipeline --papers data/sample --claims data/sample/claims.json --gold data/sample/gold.json
  python -m src.pipeline --papers /kaggle/input/xyz --set verifier=nli use_dense=true
"""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

from .claims import extract_claims
from .config import Config, parse_overrides
from .evaluate import evaluate
from .parse import load_document
from .retrieve import Retriever
from .schema import Claim
from .submit import to_submission_rows, write_csv, write_json, write_report
from .verify import verify

PAPER_EXTS = {".pdf", ".txt", ".md", ".json"}


def find_papers(path: str | Path) -> list[Path]:
    p = Path(path)
    if p.is_file():
        return [p]
    skip = {"claims.json", "gold.json"}
    return sorted(f for f in p.rglob("*") if f.suffix.lower() in PAPER_EXTS and f.name not in skip)


def load_given_claims(path: str | Path) -> dict[str, list[Claim]]:
    """Claims supplied by the organizers: JSON list or CSV with doc_id, claim_id, claim/text."""
    p = Path(path)
    if p.suffix.lower() == ".csv":
        import csv

        with p.open(encoding="utf-8") as f:
            items = list(csv.DictReader(f))
    else:
        items = json.loads(p.read_text(encoding="utf-8"))
    out: dict[str, list[Claim]] = {}
    for i, it in enumerate(items):
        doc_id = str(it.get("doc_id") or it.get("paper_id") or "doc")
        cid = str(it.get("claim_id") or it.get("id") or f"{doc_id}::g{i}")
        text = it.get("claim") or it.get("text") or ""
        out.setdefault(doc_id, []).append(Claim(cid, doc_id, text))
    return out


def process_document(chunks, claims: list[Claim], cfg: Config) -> dict:
    retriever = Retriever(chunks, cfg)
    verdicts = []
    for c in claims:
        v = verify(c, retriever.search(c), cfg, retriever.bm25.idf)
        v.evidence = v.evidence[: cfg.top_k]  # judge saw verify_k candidates, already reordered; cite the best
        verdicts.append(v.to_dict())
    return {
        "doc_id": chunks[0].doc_id if chunks else (claims[0].doc_id if claims else "?"),
        "n_chunks": len(chunks),
        "claims": [c.to_dict() for c in claims],
        "verdicts": verdicts,
    }


def run(papers: str, out_dir: str = "outputs", claims_path: str | None = None,
        gold_path: str | None = None, cfg: Config | None = None) -> dict:
    cfg = cfg or Config()
    out = Path(out_dir)
    t0 = time.time()
    given = load_given_claims(claims_path) if claims_path else None
    results = []
    for paper in find_papers(papers):
        chunks = load_document(paper)
        doc_id = paper.stem
        claims = given.get(doc_id, []) if given is not None else extract_claims(chunks, cfg)
        if not claims:
            continue
        res = process_document(chunks, claims, cfg)
        results.append(res)
        if cfg.verbose:
            print(f"[{doc_id}] chunks={res['n_chunks']} claims={len(claims)}")

    all_verdicts = [v for r in results for v in r["verdicts"]]
    claims_by_id = {c["claim_id"]: c for r in results for c in r["claims"]}
    write_csv(to_submission_rows(all_verdicts, claims_by_id), out / "submission.csv")
    write_report(results, out / "report.md")
    write_json(results, out / "results.json")

    summary = {"docs": len(results), "claims": len(all_verdicts), "seconds": round(time.time() - t0, 1)}
    if gold_path:
        gold = json.loads(Path(gold_path).read_text(encoding="utf-8"))
        summary["metrics"] = evaluate(all_verdicts, gold)
        write_json(summary["metrics"], out / "metrics.json")
    fallbacks = sum(v["rationale"].startswith("LLM_FALLBACK") for v in all_verdicts)
    if fallbacks:
        summary["llm_fallbacks"] = fallbacks  # >0 means the LLM output could not be parsed
    if cfg.verbose:
        print(json.dumps(summary, indent=2))
    return summary


def main(argv=None):
    ap = argparse.ArgumentParser(description="Trace scientific findings to their evidence.")
    ap.add_argument("--papers", required=True, help="Paper file or folder (pdf/txt/md/json)")
    ap.add_argument("--out", default="outputs")
    ap.add_argument("--claims", help="Optional: claims given by organizers (json/csv)")
    ap.add_argument("--gold", help="Optional: gold labels json for evaluation")
    ap.add_argument("--preset", default="cpu", choices=["cpu", "fast", "best", "llm"],
                    help="cpu = rules (no GPU) | fast = NLI base | best = NLI large (winner) | llm = Qwen judge")
    ap.add_argument("--set", nargs="*", default=[], help="Config overrides key=value")
    args = ap.parse_args(argv)
    cfg = Config.preset(args.preset).update(parse_overrides(args.set))
    return run(args.papers, args.out, args.claims, args.gold, cfg)


if __name__ == "__main__":
    main()
