"""Papers from any scientific field: other code/data formats, scanned PDFs, field-neutral prompts and overlaps."""
import sys
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.agent_tools import TOOL_SPECS, Toolbox  # noqa: E402
from src.citations import check_citation  # noqa: E402
from src.collection import PaperBundle, SourceFile, is_text_file, load_bundle  # noqa: E402
from src.collection_summary import detect_overlaps  # noqa: E402
from src.config import Config  # noqa: E402
from src.prompts import system_prompt  # noqa: E402


@pytest.fixture()
def physics_paper(tmp_path):
    """A non-biomedical paper: MATLAB and Stata code, a FASTA file, binary data in several formats, a zip."""
    folder = tmp_path / "08_Physics_2021_Test"
    (folder / "data").mkdir(parents=True)
    (folder / "code").mkdir()
    (folder / "paper.txt").write_text("The fitted slope was 2.0 for 3 runs.", encoding="utf-8")
    (folder / "README.md").write_text("# Physics test\n", encoding="utf-8")
    (folder / "code" / "fit.m").write_text("function y = model(x)\n  y = 2.0 * x;  % slope\nend\n", encoding="utf-8")
    (folder / "code" / "table2.do").write_text("use data/panel.dta\nregress y x\n", encoding="utf-8")
    (folder / "data" / "seqs.fasta").write_text(">seq1\nACGTACGT\n>seq2\nTTGACA\n", encoding="utf-8")
    (folder / "data" / "blob.bin").write_bytes(b"\x00\x01\x02binary\x00" * 50)
    (folder / "data" / "panel.dta").write_bytes(b"<stata_dta>\x00\x01" * 20)
    (folder / "data" / "field.mat").write_bytes(b"MATLAB 5.0 MAT-file" + b"\x00" * 120)
    with zipfile.ZipFile(folder / "data" / "runs.zip", "w") as z:
        z.writestr("runs/run_1.csv", "t,x\n0,0.0\n1,2.0\n2,4.0\n")
        z.writestr("runs/run_2.csv", "t,x\n0,0.0\n1,2.1\n")
    return folder


def test_code_and_text_files_with_any_extension_are_readable_and_citable(physics_paper):
    b = load_bundle(physics_paper)
    for rel in ("code/fit.m", "code/table2.do", "data/seqs.fasta"):
        assert is_text_file(physics_paper / rel), rel
    for rel in ("data/blob.bin", "data/panel.dta", "data/field.mat", "data/runs.zip"):
        assert not is_text_file(physics_paper / rel), rel
    tb = Toolbox(b, Config().update({"verbose": False}))
    try:
        text, err = tb.call("read_file", {"path": "code/fit.m"})
        assert not err and "     2|   y = 2.0 * x;" in text
    finally:
        tb.cleanup()
    ok = check_citation({"source": "code/fit.m", "locator": "L2", "quote": "y = 2.0 * x"}, b, {})
    assert ok["valid"] and ok["quote_verified"]
    bad = check_citation({"source": "code/fit.m", "locator": "L2", "quote": "y = 3.0 * x"}, b, {})
    assert not bad["valid"]


def test_binary_data_formats_are_explained_and_zip_contents_listed(physics_paper):
    tb = Toolbox(load_bundle(physics_paper), Config().update({"verbose": False, "run_timeout": 60}))
    try:
        listing, err = tb.call("list_files", {})
        assert not err
        assert "pandas.read_stata" in listing and "scipy.io.loadmat" in listing
        assert "runs/run_1.csv" in listing and "zipfile" in listing
        text, err = tb.call("read_file", {"path": "data/panel.dta"})
        assert not err and "pandas.read_stata" in text
        # the archive is extracted inside the scratch copy: the sandbox allows it
        out, err = tb.call("run_python", {"code": "import zipfile, pandas as pd\n"
                                                  "zipfile.ZipFile('data/runs.zip').extractall('unzipped')\n"
                                                  "print('slope', pd.read_csv('unzipped/runs/run_1.csv').x.iloc[1])"})
        assert not err and "slope 2.0" in out, out
    finally:
        tb.cleanup()


def test_run_python_explains_how_to_load_common_data_formats():
    desc = next(t for t in TOOL_SPECS if t["name"] == "run_python")["description"]
    for hint in ("read_parquet", "read_stata", "read_spss", "loadmat", "h5py", "numpy.load", "zipfile"):
        assert hint in desc, hint
    assert "R, MATLAB" in desc  # code in other languages is reimplemented in Python


def test_parquet_loads_in_the_sandbox(tmp_path):
    pytest.importorskip("pyarrow")
    folder = tmp_path / "09_Econ_2019_Test"
    (folder / "data").mkdir(parents=True)
    (folder / "paper.txt").write_text("Mean wage 15.5.", encoding="utf-8")
    pd.DataFrame({"wage": [10.0, 21.0]}).to_parquet(folder / "data" / "wages.parquet")
    tb = Toolbox(load_bundle(folder), Config().update({"verbose": False, "run_timeout": 60}))
    try:
        listing, _ = tb.call("list_files", {})
        assert "2 rows" in listing and "wage" in listing
        out, err = tb.call("run_python", {"code": "import pandas as pd\n"
                                                  "print('mean', pd.read_parquet('data/wages.parquet').wage.mean())"})
        assert not err and "mean 15.5" in out, out
    finally:
        tb.cleanup()


def _scanned_bundle(tmp_path, pages):
    b = PaperBundle(paper_id="10_Scan_1975", folder=tmp_path / "10_Scan_1975")
    b.files = [SourceFile("paper.pdf", "paper", 1000)]
    b.page_text = {"paper.pdf": pages}
    return b


def test_scanned_pdf_pages_are_citable_but_marked_unchecked(tmp_path):
    # a scanned paper: no text layer except a page number and one OCR'd page
    b = _scanned_bundle(tmp_path, ["", " 12 ", "", "Results: the mean was 4.2 mm in 30 rats. " * 5])
    img = check_citation({"source": "paper.pdf", "locator": "p.1", "quote": "mean weight 31 g"}, b, {})
    assert img["valid"] and not img["quote_verified"] and "no text layer" in img["note"]
    txt = check_citation({"source": "paper.pdf", "locator": "p.4", "quote": "mean was 4.2 mm"}, b, {})
    assert txt["valid"] and txt["quote_verified"]
    wrong = check_citation({"source": "paper.pdf", "locator": "p.4", "quote": "mean was 9.9 mm"}, b, {})
    assert not wrong["valid"]  # a page that has text is still checked
    nowhere = check_citation({"source": "paper.pdf", "locator": "", "quote": "mean weight 31 g"}, b, {})
    assert not nowhere["valid"]  # without a page there is nothing to anchor it to


def test_figure_only_page_of_a_normal_pdf_is_still_checked(tmp_path):
    text = "Results text with many words on this page, reported numbers and methods. " * 4
    b = _scanned_bundle(tmp_path, [text, text, "Fig. 3", text, text])
    fig = check_citation({"source": "paper.pdf", "locator": "p.3", "quote": "2 2"}, b, {})
    assert not fig["valid"]  # born-digital paper: a figure page is not a scanned page


def test_prompt_is_field_neutral():
    p = system_prompt(30)
    assert "any scientific field" in p
    assert "regression coefficients" in p and "effect sizes" in p
    assert "R, MATLAB, Stata" in p  # authors' code in other languages is re-implemented in Python


def _b(pid, text):
    return SimpleNamespace(paper_id=pid, readme="", chunks=[SimpleNamespace(text=text)], files=[])


def test_shared_datasets_are_detected_outside_biomedicine():
    bundles = [_b("01_A", "Data: https://doi.org/10.5281/zenodo.1234567. Trained on ImageNet and ERA5."),
               _b("02_B", "We reuse 10.5281/zenodo.1234567 with ImageNet; ERA5 reanalysis. Cocoa prices."),
               _b("03_C", "We measured the Planck constant and the cocoa yield.")]
    details = {o["detail"]: o["papers"] for o in detect_overlaps(bundles)}
    assert details["Zenodo 10.5281/zenodo.1234567"] == ["01_A", "02_B"]
    assert details["ImageNet"] == ["01_A", "02_B"] and details["ERA5"] == ["01_A", "02_B"]
    assert not any("COCO" in d or "Planck" in d for d in details)  # no false hits on ordinary words
