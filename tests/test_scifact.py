"""SciFact converter test with a tiny fixture in the real SciFact schema (no download)."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from prepare_scifact import convert  # noqa: E402

from src.pipeline import run  # noqa: E402

CORPUS = [
    {"doc_id": 101, "title": "Vitamin D and fractures", "abstract": [
        "We studied 5000 older adults over five years.",
        "Vitamin D supplementation reduced hip fracture risk by 20 percent compared with placebo.",
        "No effect on mortality was observed in the supplemented group.",
    ]},
    {"doc_id": 202, "title": "Statins", "abstract": [
        "Statin therapy lowered LDL cholesterol by 40 percent in treated patients.",
        "Muscle pain was reported by 5 percent of participants receiving statins.",
    ]},
]
CLAIMS = [
    {"id": 1, "claim": "Vitamin D supplementation reduces hip fracture risk.",
     "evidence": {"101": [{"sentences": [1], "label": "SUPPORT"}]}, "cited_doc_ids": [101]},
    {"id": 2, "claim": "Vitamin D supplementation reduces mortality.",
     "evidence": {"101": [{"sentences": [2], "label": "CONTRADICT"}]}, "cited_doc_ids": [101]},
    {"id": 3, "claim": "Statins cause hair loss.", "evidence": {}, "cited_doc_ids": [202]},
]


def _write_fixture(src: Path):
    src.mkdir(parents=True)
    (src / "corpus.jsonl").write_text("\n".join(json.dumps(d) for d in CORPUS), encoding="utf-8")
    (src / "claims_dev.jsonl").write_text("\n".join(json.dumps(c) for c in CLAIMS), encoding="utf-8")


def test_convert_and_run(tmp_path):
    src, out = tmp_path / "raw", tmp_path / "scifact"
    _write_fixture(src)
    stats = convert(src, out)
    assert stats == {"claims": 3, "docs": 2, "SUPPORTS": 1, "CONTRADICTS": 1, "NOT_ENOUGH_INFO": 1}

    gold = json.loads((out / "gold.json").read_text(encoding="utf-8"))
    assert gold[0] == {"claim_id": "1@101", "label": "SUPPORTS", "evidence_ids": ["101::s1"]}

    summary = run(str(out / "papers"), str(tmp_path / "o"), str(out / "claims.json"), str(out / "gold.json"))
    assert summary["claims"] == 3
    assert summary["metrics"]["recall@3"] == 1.0  # right sentence is among the cited evidence for both claims
