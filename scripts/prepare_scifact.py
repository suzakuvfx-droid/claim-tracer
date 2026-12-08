"""Convert SciFact (allenai) into this pipeline's format, to test the strong modes before the hackathon.

SciFact files: corpus.jsonl  {doc_id, title, abstract: [sentences]}
               claims_dev.jsonl {id, claim, evidence: {doc_id: [{sentences: [i], label: SUPPORT|CONTRADICT}]}, cited_doc_ids}

Output (--out):
  papers/<doc_id>.json   list of {id: "<doc>::s<i>", text, section: "abstract"}  (one chunk per sentence)
  claims.json            one row per (claim, cited doc)
  gold.json              {claim_id, label, evidence_ids}

Usage:
  python scripts/prepare_scifact.py --download --out data/scifact          (Kaggle, internet ON)
  python scripts/prepare_scifact.py --src path/to/scifact/data --out data/scifact
"""
from __future__ import annotations

import argparse
import json
import tarfile
import urllib.request
from pathlib import Path

URL = "https://scifact.s3-us-west-2.amazonaws.com/release/latest/data.tar.gz"
LABEL_MAP = {"SUPPORT": "SUPPORTS", "CONTRADICT": "CONTRADICTS"}


def download(dest: Path) -> Path:
    dest.mkdir(parents=True, exist_ok=True)
    tgz = dest / "scifact.tar.gz"
    if not tgz.exists():
        print("downloading", URL)
        urllib.request.urlretrieve(URL, tgz)
    with tarfile.open(tgz) as t:
        t.extractall(dest, filter="data")
    hits = list(dest.rglob("corpus.jsonl"))
    if not hits:
        raise FileNotFoundError("corpus.jsonl not found after extracting")
    return hits[0].parent


def read_jsonl(path: Path) -> list[dict]:
    with path.open(encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def convert(src: Path, out: Path, split: str = "dev", limit: int | None = None) -> dict:
    corpus = {str(d["doc_id"]): d for d in read_jsonl(src / "corpus.jsonl")}
    claims_raw = read_jsonl(src / f"claims_{split}.jsonl")
    if limit:
        claims_raw = claims_raw[:limit]

    claims, gold, used_docs = [], [], set()
    for c in claims_raw:
        evidence = {str(k): v for k, v in (c.get("evidence") or {}).items()}
        for doc in (str(d) for d in c.get("cited_doc_ids", [])):
            if doc not in corpus:
                continue
            used_docs.add(doc)
            cid = f"{c['id']}@{doc}"
            claims.append({"doc_id": doc, "claim_id": cid, "claim": c["claim"]})
            rationales = evidence.get(doc, [])
            if rationales:
                label = LABEL_MAP[rationales[0]["label"]]
                ev = sorted({i for r in rationales for i in r["sentences"]})
                gold.append({"claim_id": cid, "label": label, "evidence_ids": [f"{doc}::s{i}" for i in ev]})
            else:
                gold.append({"claim_id": cid, "label": "NOT_ENOUGH_INFO", "evidence_ids": []})

    papers = out / "papers"
    papers.mkdir(parents=True, exist_ok=True)
    for doc in used_docs:
        d = corpus[doc]
        rows = [{"id": f"{doc}::s{i}", "text": s, "section": "abstract"} for i, s in enumerate(d["abstract"])]
        (papers / f"{doc}.json").write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
    (out / "claims.json").write_text(json.dumps(claims, ensure_ascii=False, indent=1), encoding="utf-8")
    (out / "gold.json").write_text(json.dumps(gold, ensure_ascii=False, indent=1), encoding="utf-8")

    stats = {"claims": len(claims), "docs": len(used_docs)}
    for lab in ("SUPPORTS", "CONTRADICTS", "NOT_ENOUGH_INFO"):
        stats[lab] = sum(g["label"] == lab for g in gold)
    print(json.dumps(stats))
    return stats


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", help="folder with corpus.jsonl and claims_<split>.jsonl")
    ap.add_argument("--download", action="store_true")
    ap.add_argument("--out", default="data/scifact")
    ap.add_argument("--split", default="dev")
    ap.add_argument("--limit", type=int, default=None, help="only the first N claims")
    a = ap.parse_args(argv)
    out = Path(a.out)
    src = download(out / "raw") if a.download else Path(a.src)
    return convert(src, out, a.split, a.limit)


if __name__ == "__main__":
    main()
