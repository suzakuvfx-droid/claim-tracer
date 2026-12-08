"""Fast tests (no GPU, no downloads). Run: python -m pytest -q"""
from pathlib import Path

from src.claims import extract_claims
from src.config import Config
from src.evaluate import label_metrics, mrr, recall_at_k
from src.parse import chunks_from_json, load_document, split_sentences
from src.pipeline import load_given_claims, run
from src.retrieve import Retriever
from src.schema import Claim

SAMPLE = Path(__file__).resolve().parents[1] / "data" / "sample"


def test_parse_sections_and_skips_references():
    chunks = load_document(SAMPLE / "paper.txt")
    sections = {c.section for c in chunks}
    assert {"abstract", "methods", "results", "discussion", "conclusion"} <= sections
    assert "references" not in sections
    assert any(c.kind == "caption" for c in chunks)
    assert len({c.chunk_id for c in chunks}) == len(chunks)


def test_parse_json_shapes():
    data = {"abstract": "We found X improves Y by 20 percent in mice.", "sections": [
        {"title": "Results", "paragraphs": ["Y improved by 20 percent with X (p < 0.01) in all mice."]}]}
    chunks = chunks_from_json(data, "d")
    assert [c.section for c in chunks] == ["abstract", "results"]


def test_sentence_split_keeps_decimals_and_abbrev():
    s = split_sentences("Values rose 3.1 points (Fig. 2). We found e.g. more sleep. Done here.")
    assert len(s) == 3 and "3.1" in s[0]


def test_claim_extraction_finds_results():
    chunks = load_document(SAMPLE / "paper.txt")
    claims = extract_claims(chunks, Config())
    texts = " ".join(c.text for c in claims)
    assert claims and "3.1" in texts
    assert all("we aim" not in c.text.lower() for c in claims)


def test_retrieval_finds_right_paragraph():
    chunks = load_document(SAMPLE / "paper.txt")
    r = Retriever(chunks, Config())
    hits = r.search(Claim("x", "paper", "Daytime sleepiness Epworth score decreased by 1.8 points"))
    assert hits[0].chunk_id == "paper::p8"


def test_metrics():
    assert recall_at_k([["a", "b"]], [["b"]], 1) == 0.0
    assert recall_at_k([["a", "b"]], [["b"]], 2) == 1.0
    assert mrr([["a", "b"]], [["b"]]) == 0.5
    m = label_metrics(["SUPPORTS", "CONTRADICTS"], ["SUPPORTS", "SUPPORTS"])
    assert m["accuracy"] == 0.5


def test_extract_json_returns_outer_object_not_inner_list():
    from src.llm import extract_json

    text = 'Sure! ```json\n{"label": "SUPPORTS", "confidence": 0.9, "evidence_ids": ["a::s1", "a::s2"]}\n``` Done.'
    assert extract_json(text)["label"] == "SUPPORTS"
    assert extract_json('[{"claim": "x"}]') == [{"claim": "x"}]
    assert extract_json('{"a": 1} trailing {"b": 2}') == {"a": 1}
    assert extract_json("no json here") is None


def test_resolve_finds_local_model_copy(tmp_path):
    from src.models import resolve

    nested = tmp_path / "kaggle-save-models" / "models" / "MoritzLaurer__DeBERTa-x"
    nested.mkdir(parents=True)
    (nested / "config.json").write_text("{}")
    assert resolve("MoritzLaurer/DeBERTa-x", (str(tmp_path),)) == str(nested)
    assert resolve("org/not-saved", (str(tmp_path),)) == "org/not-saved"  # falls back to Hub name


def test_normalize_label():
    from src.verify import normalize_label

    assert normalize_label("Supported") == "SUPPORTS"
    assert normalize_label("refutes") == "CONTRADICTS"
    assert normalize_label("NEI") == "NOT_ENOUGH_INFO"
    assert normalize_label("not enough info") == "NOT_ENOUGH_INFO"
    assert normalize_label("maybe") is None


def test_end_to_end(tmp_path):
    summary = run(str(SAMPLE / "paper.txt"), str(tmp_path), str(SAMPLE / "claims.json"), str(SAMPLE / "gold.json"))
    assert summary["claims"] == len(load_given_claims(SAMPLE / "claims.json")["paper"])
    assert (tmp_path / "submission.csv").exists() and (tmp_path / "report.md").exists()
    assert summary["metrics"]["recall@3"] >= 0.8
