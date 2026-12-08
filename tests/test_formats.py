"""PDF reading order (multi-column pages) and the data formats of the competition collection:
.rda (R data), .xls, and extensionless text files such as DESCRIPTION. No network, no API key."""
import random
from pathlib import Path

import pandas as pd
import pytest

from src.agent_tools import Toolbox, r_data_summary, sheet_lines
from src.citations import check_citation
from src.collection import load_bundle
from src.config import Config
from src.parse import flow_lines, page_paragraphs, words_to_paragraphs

ROOT = Path(__file__).resolve().parents[1]
REAL = ROOT / "competition_data" / "AI_Robotix_Hackathon_Papers"


# ---------------------------------------------------------------- synthetic two-column page
def _word(text, x0, top, w=34.0, h=10.0):
    return {"text": text, "x0": x0, "x1": x0 + w, "top": top, "bottom": top + h}


def _column(prefix, x_start, top0=50.0, n_lines=40, seed=1):  # a real journal column has ~40-60 lines
    """Justified running text, like a journal column: words per line and word widths vary, so word gaps do not
    line up from row to row (aligned gaps = a table), and every line spans the full column width."""
    rnd, out = random.Random(seed), []
    for i in range(n_lines):
        n_words = rnd.randint(6, 9)
        widths = [rnd.uniform(8, 40) for _ in range(n_words)]
        scale = min(1.0, 190.0 / sum(widths))
        widths = [w * scale for w in widths]
        gap = (220.0 - sum(widths)) / (n_words - 1)
        x = x_start
        for k, w in enumerate(widths):
            out.append(_word(f"{prefix}{i}x{k}", x, top0 + i * 12, w))
            x += w + gap
    return out


LEFT, RIGHT = _column("a", 50, seed=1), _column("b", 320, seed=2)
TITLE = [_word(f"Title{k}", 50 + k * 38, 20) for k in range(13)]  # full-width title across the gutter


class _FakePage:
    width = 600.0

    def __init__(self, stream_words):
        self.stream_words = stream_words

    def extract_words(self, use_text_flow=False):
        if use_text_flow:
            return list(self.stream_words)
        return sorted(TITLE + LEFT + RIGHT, key=lambda w: (w["top"], w["x0"]))


def _order_ok(text: str) -> bool:
    return text.index("Title0") < text.index("a0x0") < text.index("a39x0") < text.index("b0x0")


def test_flow_lines_follow_the_content_stream_column_by_column():
    lines = flow_lines(LEFT + RIGHT)
    assert len(lines) == 80
    assert lines[0]["text"].startswith("a0x0") and lines[9]["text"].startswith("a9x0")
    assert lines[40]["text"].startswith("b0x0")  # jumping back up to the right column starts a new line
    assert sum(len(ln["text"].split()) for ln in lines) == len(LEFT + RIGHT)


def test_words_to_paragraphs_reads_left_column_then_right():
    rows_order = sorted(TITLE + LEFT + RIGHT, key=lambda w: (w["top"], w["x0"]))  # interleaved by row
    paras = words_to_paragraphs(rows_order, 600.0)
    text = "\n".join(paras)
    assert paras[0].startswith("Title0") and "Title12" in paras[0]  # the title row is kept whole
    assert text.index("a39x0") < text.index("b0x0")  # whole left column before the right one
    assert " b" not in paras[1] and paras[2].startswith("b0x0")  # rows are never glued across the gutter


def test_page_paragraphs_uses_stream_order_and_falls_back_when_scrambled():
    assert _order_ok("\n".join(page_paragraphs(_FakePage(TITLE + LEFT + RIGHT))))
    scrambled = TITLE + LEFT + RIGHT
    random.Random(0).shuffle(scrambled)  # a broken content stream: only short fragments
    assert _order_ok("\n".join(page_paragraphs(_FakePage(scrambled))))


# ---------------------------------------------------------------- .rda + extensionless text
@pytest.fixture()
def r_paper(tmp_path):
    import rdata

    folder = tmp_path / "07_Rdata_2020_Test"
    (folder / "data" / "docs").mkdir(parents=True)
    (folder / "paper.txt").write_text("We found 3 mutated genes in 2 samples.", encoding="utf-8")
    (folder / "README.md").write_text("# R data test\n", encoding="utf-8")
    # object dtype: with pyarrow installed pandas 3 stores text as Arrow strings, which rdata cannot write
    df = pd.DataFrame({"gene": ["IDH1", "TP53", "PTEN"], "mutated": [2, 1, 1]}).astype({"gene": object})
    rdata.write_rda(folder / "data" / "GBM.rda", {"GeneAlter": df})
    (folder / "data" / "docs" / "DESCRIPTION").write_text("Package: GBMdata\nVersion: 1.2.0\nTitle: Gene data\n",
                                                          encoding="utf-8")
    return folder


def test_rda_is_listed_explained_and_loaded_in_the_sandbox(r_paper):
    assert "GeneAlter: DataFrame 3 rows x 2 cols [gene, mutated]" in r_data_summary(r_paper / "data" / "GBM.rda")
    tb = Toolbox(load_bundle(r_paper), Config().update({"verbose": False, "run_timeout": 60}))
    try:
        listing, err = tb.call("list_files", {})
        assert not err and "GeneAlter" in listing and "R data" in listing
        text, err = tb.call("read_file", {"path": "data/GBM.rda"})
        assert not err and "binary R data" in text and "rdata.read_rda" in text
        out, err = tb.call("run_python", {"code": "import rdata\n"
                                                  "df = rdata.read_rda('data/GBM.rda')['GeneAlter']\n"
                                                  "print('total mutated', int(df.mutated.sum()))"})
        assert not err and "total mutated 4" in out, out
    finally:
        tb.cleanup()


def test_extensionless_text_files_are_readable_and_citable(r_paper):
    b = load_bundle(r_paper)
    tb = Toolbox(b, Config().update({"verbose": False}))
    try:
        text, err = tb.call("read_file", {"path": "data/docs/DESCRIPTION"})
        assert not err and "     2| Version: 1.2.0" in text
    finally:
        tb.cleanup()
    ok = check_citation({"source": "data/docs/DESCRIPTION", "locator": "L2", "quote": "Version: 1.2.0"}, b, {})
    assert ok["valid"] and ok["quote_verified"]
    bad = check_citation({"source": "data/docs/DESCRIPTION", "locator": "L2", "quote": "Version: 9.9"}, b, {})
    assert not bad["valid"]


# ---------------------------------------------------------------- the real collection (skipped if not extracted)
@pytest.mark.skipif(not REAL.exists(), reason="competition data not extracted")
def test_real_collection_rda_and_xls_open():
    rda = next(REAL.glob("04_*/data/*.rda"))
    summary = r_data_summary(rda)
    assert "GeneAlterGBM" in summary and "rows x" in summary
    xls = next(REAL.glob("05_*/data/*.xls"))
    assert sheet_lines(xls)  # .xls needs xlrd
