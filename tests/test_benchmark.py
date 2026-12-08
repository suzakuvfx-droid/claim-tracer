"""The synthetic multi-field benchmark: built, loadable in the sandbox, reviewable, and scored (no API spend)."""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from src.agent import MockAgent  # noqa: E402
from src.agent_tools import Toolbox  # noqa: E402
from src.collection import load_bundle, short_id  # noqa: E402
from src.config import Config  # noqa: E402
from src.review import review_collection  # noqa: E402
from src.statcheck import check_bundle  # noqa: E402

LOAD = {  # one script per paper: the format really opens inside run_python's sandbox
    "01": "import pandas as pd\ndf = pd.read_spss('data/experiment.sav')\nprint('rows', len(df), list(df.columns))",
    "02": "import pandas as pd\ndf = pd.read_parquet('data/county_panel.parquet')\nprint('rows', len(df))",
    "03": "import scipy.io\nm = scipy.io.loadmat('data/loading.mat')\nprint('rows', m['mass_g'].size)",
    "04": "import zipfile, pandas as pd\nzipfile.ZipFile('data/stations.zip').extractall('u')\n"
          "print('rows', len(pd.read_csv('u/stations/station_01.csv')))",
}


@pytest.fixture(scope="module")
def bench(tmp_path_factory):
    import make_benchmark

    tmp = tmp_path_factory.mktemp("bench")
    key = make_benchmark.main(tmp / "benchmark", tmp / "key.json")
    return tmp / "benchmark", tmp / "key.json", key


def test_benchmark_has_four_fields_and_the_key_stays_outside(bench):
    col, key_path, key = bench
    assert [p["field"] for p in key["papers"]] == ["psychology", "economics", "physics", "climate science"]
    assert not any(p.suffix == ".json" for p in col.rglob("*"))  # the reviewer can never read the answers
    for p in key["papers"]:
        text = (col / p["folder"] / "paper.md").read_text(encoding="utf-8")
        for err in p["planted_errors"]:
            assert any(s in text for s in err["signatures"]), err["id"]  # the wrong value is really printed


def test_every_format_is_listed_and_opens_in_the_sandbox(bench):
    col, _, key = bench
    for p in key["papers"]:
        tb = Toolbox(load_bundle(col / p["folder"]), Config().update({"verbose": False, "run_timeout": 90}))
        try:
            listing, err = tb.call("list_files", {})
            assert not err and "could not inspect" not in listing, listing
            out, err = tb.call("run_python", {"code": LOAD[p["folder"][:2]]})
            assert not err and "rows" in out and "Traceback" not in out, (p["folder"], out)
        finally:
            tb.cleanup()


def test_statcheck_flags_the_planted_p_value_and_passes_the_control(bench):
    col, _, key = bench
    psych = check_bundle(load_bundle(col / key["papers"][0]["folder"]))
    assert any(not r["consistent"] and r["decision_error"] and ".021" in r["quote"] for r in psych)
    climate = check_bundle(load_bundle(col / key["papers"][3]["folder"]))
    assert climate and all(r["consistent"] for r in climate)


def test_mock_review_and_scoring(bench, tmp_path):
    import score_benchmark

    col, key_path, key = bench
    review_collection(str(col), str(tmp_path), Config().update({"verbose": False, "run_timeout": 30}),
                      agent=MockAgent(Config()))
    result = score_benchmark.score(tmp_path, key_path)
    assert result["total"]["papers_scored"] == 4 and result["total"]["found"] == 0  # the mock finds nothing
    # a dossier that flags the doubled coefficient is scored as finding it
    econ = key["papers"][1]
    pid = short_id(econ["folder"])
    f = tmp_path / "dossiers" / f"{pid}.json"
    d = json.loads(f.read_text(encoding="utf-8"))
    d["reporting_gaps"]["documented_problems"] = [
        {"text": f"Abstract says {econ['planted_errors'][0]['signatures'][0]} points; Table 2 and the data give "
                 f"{econ['true_values']['beta']:.2f}.", "citations": []}]
    d["recommendation"]["decision"] = "Major revision"
    f.write_text(json.dumps(d), encoding="utf-8")
    result = score_benchmark.score(tmp_path, key_path)
    row = next(r for r in result["papers"] if r["paper"] == pid)
    assert row["found"] == 1 and row["decision_ok"] and not row["unexplained_flags"]
    assert "Planted errors found: 1 of 5" in score_benchmark.render(result)
