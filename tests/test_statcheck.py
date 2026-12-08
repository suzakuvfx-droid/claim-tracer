"""Deterministic statcheck-style consistency check of reported statistics (any field, no data needed)."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.statcheck import check_text  # noqa: E402


def _one(text):
    found = check_text(text)
    assert len(found) == 1, found
    return found[0]


def test_consistent_apa_results_pass():
    for s in ["t(28) = 2.10, p = .045", "F(2, 57) = 3.40, p = .040", "χ2(1, N = 90) = 4.20, p = .040",
              "r(48) = .30, p = .034", "z = 2.44, p = .015", "t(120) = −3.95, p < .001", "F(1, 30) = 0.50, p > .05"]:
        r = _one(s)
        assert r["consistent"], (s, r)


def test_inconsistent_p_is_flagged_with_the_recomputed_value():
    r = _one("the effect was significant, t(28) = 1.20, p = .03")
    assert not r["consistent"] and r["decision_error"]  # 1.20 on 28 df gives p = .24, not < .05
    assert 0.23 < r["computed_p"] < 0.25 and r["quote"] == "t(28) = 1.20, p = .03"
    r = _one("F(2, 57) = 3.40, p = .004")
    assert not r["consistent"] and not r["decision_error"]  # wrong p, same conclusion at .05


def test_rounding_of_the_statistic_is_allowed():
    # t = 1.96 on 1000 df gives p = .0503; t could be 1.955-1.965, so p = .05 is consistent
    assert _one("t(1000) = 1.96, p = .05")["consistent"]


def test_pdf_quirks_are_handled_and_the_quote_is_verbatim():
    text = "results: t(28) ¼ 1.20, p ¼ .03 in the main test"  # '=' extracted as '¼' from older PDFs
    r = _one(text)
    assert not r["consistent"] and r["quote"] == "t(28) ¼ 1.20, p ¼ .03" and r["quote"] in text


def test_ratio_confidence_interval_must_agree_with_p():
    ok = _one("OR 1.52 (95% CI 1.10–2.10), p = 0.011")
    assert ok["consistent"]
    bad = _one("HR = 0.80 (95% CI, 0.60-1.07); P = 0.01")  # CI includes 1, so p cannot be < .05
    assert not bad["consistent"] and bad["decision_error"]


def test_results_are_plain_json_types():
    import json

    results = check_text("t(28) = 1.20, p = .03; OR 1.52 (95% CI 1.10–2.10), p = 0.011")
    assert json.loads(json.dumps(results)) == results  # numpy bools once broke writing the dossier


def test_text_without_statistics_gives_nothing():
    assert check_text("We enrolled 240 participants (p. 4, Table 2). The mean age was 54.2.") == []


def test_reviewer_is_told_and_dossier_keeps_the_check(tmp_path):
    from src.collection import PaperBundle, SourceFile
    from src.dossier import normalize_dossier, render_markdown
    from src.prompts import task_message

    b = PaperBundle(paper_id="11_Psych_2015", folder=tmp_path / "11_Psych_2015")
    b.files = [SourceFile("paper.pdf", "paper", 1000)]
    b.paper_file = tmp_path / "11_Psych_2015" / "paper.pdf"
    b.page_text = {"paper.pdf": ["Priming worked, t(28) = 1.20, p = .03. Mood: F(2, 57) = 3.40, p = .040."]}
    msg = task_message(b, "- paper.pdf", None)
    assert "1 do not match" in msg and "t(28) = 1.20, p = .03" in msg and "p.1" in msg
    d = normalize_dossier({"summary": "x"}, b, {})
    assert [s["consistent"] for s in d["statistics_check"]] == [False, True]
    md = render_markdown(d, {})
    assert "statistics check" in md and "1 inconsistent" in md and "changes the significance decision" in md
