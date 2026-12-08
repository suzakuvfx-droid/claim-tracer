"""The Kaggle notebook's code-loading cell, run outside Kaggle: /kaggle paths become temp folders and the GitHub
repository becomes this local one (git clone of a path), so nothing goes to the network."""
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import build_review_notebook as nb  # noqa: E402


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


def test_notebook_uses_the_code_dataset_when_it_is_attached(tmp_path):
    inp, work = tmp_path / "input", tmp_path / "working"
    (inp / "claim-tracer-src" / "src").mkdir(parents=True)
    (inp / "claim-tracer-src" / "src" / "review.py").write_text("# dataset copy\n")
    done = _run_cell(inp, work)
    assert done.returncode == 0, done.stderr
    assert (work / "src" / "review.py").read_text() == "# dataset copy\n"
    assert not (work / "claim-tracer").exists()  # no clone
