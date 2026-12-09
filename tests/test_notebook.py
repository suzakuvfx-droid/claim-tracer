"""The Kaggle notebook's code-loading cell, run outside Kaggle: /kaggle paths become temp folders and the GitHub
repository becomes this local one (git clone of a path), so nothing goes to the network."""
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import build_review_notebook as nb


def _run_cell(inp: Path, work: Path) -> subprocess.CompletedProcess:
    code = nb.FIND_CODE.split("\nfor pkg in")[0]  # without the pip installs of missing packages
    code = (code.replace("'/kaggle/input'", repr(str(inp))).replace("'/kaggle/working'", repr(str(work)))
            .replace(repr(nb.REPO), repr(str(ROOT))))
    code += "\nprint('Code loaded from', os.path.dirname(p))"
    return subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=False)


@pytest.mark.skipif(shutil.which("git") is None, reason="git not installed")
def test_notebook_clones_the_repository_when_the_code_dataset_is_not_attached(tmp_path):
    inp, work = tmp_path / "input", tmp_path / "working"
    (inp / "AI_Robotix_Hackathon_Papers" / "01_X_2026_Y").mkdir(parents=True)
    first = _run_cell(inp, work)
    assert first.returncode == 0, first.stderr
    assert (work / "src" / "review.py").exists() and (work / "src" / "sandbox_guard.py").exists()
    assert "claim-tracer" in first.stdout
    again = _run_cell(inp, work)  # Run All a second time: the clone is reused, not cloned over
    assert again.returncode == 0, again.stderr


def _run_find_papers(inp: Path) -> subprocess.CompletedProcess:
    cell = next(src for kind, src in nb.CELLS if src.startswith("# 3) Find the collection"))
    code = "import glob, os\n" + cell.replace("'/kaggle/input/", repr(str(inp))[:-1] + "/")
    return subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=False)


def test_notebook_without_the_paper_collection_stops_with_a_clear_message(tmp_path):
    inp = tmp_path / "input"
    (inp / "claim-tracer-src" / "src").mkdir(parents=True)  # some other input, but no paper.pdf anywhere
    done = _run_find_papers(inp)
    assert done.returncode != 0  # Run All stops here instead of failing later with a TypeError
    assert "Add Input" in done.stderr and "TypeError" not in done.stderr


def test_notebook_finds_the_paper_collection_wherever_kaggle_mounts_it(tmp_path):
    inp = tmp_path / "input"
    for paper in ("01_A_2020_X", "02_B_2021_Y"):
        folder = inp / "competitions" / "ai-robotix-hackathon" / "AI_Robotix_Hackathon_Papers" / paper
        folder.mkdir(parents=True)
        (folder / "paper.pdf").write_bytes(b"%PDF-1.4")
    done = _run_find_papers(inp)
    assert done.returncode == 0, done.stderr
    assert "2 papers in" in done.stdout and done.stdout.rstrip().endswith("02_B_2021_Y")
    assert "AI_Robotix_Hackathon_Papers" in done.stdout


def test_notebook_uses_the_code_dataset_when_it_is_attached(tmp_path):
    inp, work = tmp_path / "input", tmp_path / "working"
    (inp / "claim-tracer-src" / "src").mkdir(parents=True)
    (inp / "claim-tracer-src" / "src" / "review.py").write_text("# dataset copy\n")
    done = _run_cell(inp, work)
    assert done.returncode == 0, done.stderr
    assert (work / "src" / "review.py").read_text() == "# dataset copy\n"
    assert not (work / "claim-tracer").exists()  # no clone
