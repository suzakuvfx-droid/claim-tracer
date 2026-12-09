"""Tests for the reviewing agent (no network, no GPU). The Claude loop is tested with a fake client."""
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from src.agent import ClaudeAgent, MockAgent
from src.agent_tools import Toolbox
from src.citations import check_citation, quote_in
from src.collection import load_bundle, load_collection, short_id
from src.config import Config
from src.dossier import normalize_dossier, render_markdown
from src.prompts import DECISION_CRITERIA
from src.review import review_collection

COL = ROOT / "data" / "sample_collection"
P1 = COL / "01_Demo_2026_Exercise_Sleep"


@pytest.fixture(scope="module", autouse=True)
def sample_collection():
    import make_sample_collection

    make_sample_collection.main()


def cfg():
    return Config().update({"verbose": False, "run_timeout": 20})


def test_short_id_and_bundle():
    assert short_id("01_Meigs_2008_Type_2_Diabetes") == "01_Meigs_2008"
    b = load_bundle(P1)
    kinds = {f.rel: f.kind for f in b.files}
    assert kinds["paper.txt"] == "paper" and kinds["data/trial_outcomes.csv"] == "data"
    assert b.n_pages == 1 and b.chunks
    assert len(load_collection(COL)) == 2


def test_toolbox_tools_and_sandbox(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test-not-a-real-key")
    tb = Toolbox(load_bundle(P1), cfg())
    try:
        listing, err = tb.call("list_files", {})
        assert not err and "240 data rows" in listing and "psqi_improvement" in listing
        text, err = tb.call("read_file", {"path": "data/trial_outcomes.csv", "start_line": 1, "num_lines": 2})
        assert not err and "     1| id,group" in text
        out, err = tb.call("run_python", {"code": "import os, pandas as pd\n"
                                                  "print(pd.read_csv('data/trial_outcomes.csv').completed.sum())\n"
                                                  "print('KEY', os.environ.get('ANTHROPIC_API_KEY'))"})
        assert not err and "221" in out and "KEY None" in out  # secrets never reach model-written code
        assert tb.runs["R1"].returncode == 0
        bad, err = tb.call("read_file", {"path": "../../secret.txt"})
        assert "not found" in bad.lower()
        _, err = tb.call("run_python", {"code": ""})
        assert err  # invalid input is rejected before running
    finally:
        tb.cleanup()


def test_quote_matching_tolerates_spacing_and_hyphens():
    assert quote_in("p < 0.001", "difference 2.7 (p<0.001) was")
    assert quote_in("226 (94 %) completed", "Of the 240, 226 (94%) completed the trial")
    assert not quote_in("228 completed", "226 (94%) completed the trial")


def test_check_citation_variants():
    b = load_bundle(P1)
    runs = {"R1": SimpleNamespace(stdout="completers: 221\n", code="print(1)", returncode=0)}
    ok = check_citation({"source": "paper.txt", "locator": "p.1", "quote": "226 (94%) completed the trial"}, b, runs)
    assert ok["valid"] and ok["quote_verified"] and ok["location"].startswith("paper.txt p.1")
    moved = check_citation({"source": "data/trial_outcomes.csv", "locator": "L5", "quote": "id,group,completed"}, b, runs)
    assert moved["valid"] and moved["quote_verified"] and "L1" in moved["location"] and "corrected" in moved["note"]
    run = check_citation({"source": "R1", "locator": "", "quote": "221"}, b, runs)
    assert run["valid"] and run["quote_verified"]
    fake = check_citation({"source": "data/made_up.csv", "locator": "L1", "quote": "x"}, b, runs)
    assert not fake["valid"]
    assert not check_citation({"source": "R9", "locator": "", "quote": ""}, b, runs)["valid"]
    # an invented quote on a real page / file / run is never evidence
    invented = check_citation({"source": "paper.txt", "locator": "p.1", "quote": "all 240 participants completed"}, b, runs)
    assert not invented["valid"] and "quote not found" in invented["note"]
    assert not check_citation({"source": "data/trial_outcomes.csv", "locator": "L1", "quote": "hazard ratio"}, b, runs)["valid"]
    assert not check_citation({"source": "R1", "locator": "", "quote": "completers: 226"}, b, runs)["valid"]
    # the folder name (longer than the paper id) is accepted as a prefix
    long = check_citation({"source": f"{P1.name}/paper.txt", "locator": "p.1", "quote": "226 (94%) completed"}, b, runs)
    assert long["valid"] and long["source"] == "paper.txt"


def test_quote_cited_to_the_wrong_run_is_moved_to_the_run_that_printed_it():
    # real case (Parsons 2008): the row was printed by R1 but cited as R2, and was discarded
    b = load_bundle(P1)
    runs = {"R1": SimpleNamespace(stdout="BR20P    44    4    0\nBR28P     0    0    1\n", code="print(t)", returncode=0),
            "R2": SimpleNamespace(stdout="BR28P rows\n850  CDKN2A  Del  BR28P\n", code="print(r)", returncode=0)}
    moved = check_citation({"source": "R2", "locator": "", "quote": "BR28P    0    0    1"}, b, runs)
    assert moved["valid"] and moved["quote_verified"] and moved["source"] == "R1"
    assert "corrected from R2 to R1" in moved["note"]
    gone = check_citation({"source": "R7", "locator": "", "quote": "BR28P    0    0    1"}, b, runs)
    assert gone["valid"] and gone["source"] == "R1"  # a run id that does not exist is corrected the same way
    # a quote printed by no run is still never evidence
    assert not check_citation({"source": "R2", "locator": "", "quote": "BR28P    9    9    9"}, b, runs)["valid"]


def test_run_python_tells_the_model_the_installed_library_versions():
    # real case (Mathys 2019, R11): DataFrame.applymap no longer exists in pandas 3, the run failed and was redone
    from importlib.metadata import version

    from src.agent_tools import tool_specs
    desc = next(s for s in tool_specs() if s["name"] == "run_python")["description"]
    assert f"pandas {version('pandas')}" in desc and f"numpy {version('numpy')}" in desc
    assert "DataFrame.map" in desc


def test_prompt_says_how_to_cite_a_value_read_from_a_figure():
    # real case (Mathys 2019): two quotes of labels drawn inside a figure ('2 2') were discarded
    from src.prompts import system_prompt
    p = system_prompt(30)
    assert "inside a figure" in p and "caption" in p


def test_quote_matching_keeps_decimal_points():
    assert not quote_in("OR 1.25", "the OR was 12.5 overall")
    assert not quote_in("AUC 0.90", "AUC 9.0")
    assert quote_in("C statistic was 0.900", "The C statistic was 0.900. In model C")
    long_q = "the mean improvement in the exercise group was 3.1 points versus 0.4 points"
    assert quote_in(long_q, "the mean improvement in the exercise group was 3.1 points versus 0.4 points")
    assert not quote_in(long_q, "the mean improvement in the exercise group was 3.1 points versus 0.9 points")


def test_readme_is_not_an_analysis_run():
    b = load_bundle(P1)
    line = next(x.strip() for x in (P1 / "README.md").read_text(encoding="utf-8").splitlines() if len(x.strip()) > 12)
    raw = {"main_claims": [{"id": "c1", "claim": "x"}],
           "evidence_check": [{"claim_id": "C1", "verdict": "Supported", "reproduction": "Verified",
                               "citations": [{"source": "README.md", "locator": "L1", "quote": line[:60]}]}]}
    d = normalize_dossier(raw, b, {})
    assert len(d["evidence_check"]) == 1  # 'c1' and 'C1' are the same claim
    e = d["evidence_check"][0]
    assert e["verdict"] == "Supported" and e["reproduction"] == "Impossible to assess"


def test_sandbox_blocks_network_programs_and_home(tmp_path, monkeypatch):
    home = tmp_path / "home"
    (home / ".secrets").mkdir(parents=True)
    (home / ".secrets" / "key.txt").write_text("TOPSECRET", encoding="utf-8")
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.setenv("HOME", str(home))
    tb = Toolbox(load_bundle(P1), cfg())
    code = (
        "import os, socket, subprocess, pandas as pd\n"
        "print('rows', len(pd.read_csv('data/trial_outcomes.csv')))\n"
        "def t(name, fn):\n"
        "    try:\n        fn(); print(name, 'ALLOWED')\n"
        "    except PermissionError as e:\n        print(name, 'BLOCKED')\n"
        "t('net', lambda: socket.create_connection(('example.com', 80), timeout=2))\n"
        "t('proc', lambda: subprocess.run(['python', '--version']))\n"
        f"t('home', lambda: print(open(r'{home / '.secrets' / 'key.txt'}').read()))\n")
    try:
        out, err = tb.call("run_python", {"code": code})
        assert not err and "rows 240" in out
        assert "net BLOCKED" in out and "proc BLOCKED" in out and "home BLOCKED" in out
        assert "TOPSECRET" not in out
    finally:
        tb.cleanup()


def test_guards_downgrade_unsupported_verdicts():
    b = load_bundle(P1)
    runs = {"R1": SimpleNamespace(stdout="221", code="", returncode=0)}
    raw = {"summary": "word " * 200,
           "main_claims": [{"id": "C1", "claim": "226 completed", "citations": []},
                           {"id": "C2", "claim": "PSQI improved", "citations": []},
                           {"id": "C3", "claim": "never checked", "citations": []}],
           "evidence_check": [
               {"claim_id": "C1", "verdict": "Not supported", "reproduction": "Contradicted",
                "citations": [{"source": "R1", "locator": "", "quote": "221"}]},
               {"claim_id": "C2", "verdict": "Supported", "reproduction": "Verified",  # only an invented file cited
                "citations": [{"source": "data/ghost.csv", "locator": "L2", "quote": "3.1"}]}],
           "recommendation": {"decision": "major revision", "confidence": "medium", "justification": "x"}}
    d = normalize_dossier(raw, b, runs)
    ev = {e["claim_id"]: e for e in d["evidence_check"]}
    assert ev["C1"]["verdict"] == "Not supported" and ev["C1"]["reproduction"] == "Contradicted"
    assert ev["C2"]["verdict"] == "Cannot be assessed" and ev["C2"]["reproduction"] == "Impossible to assess"
    assert ev["C3"]["verdict"] == "Cannot be assessed"  # missing entry is added, not silently dropped
    assert len(d["summary"].split()) <= 151 and d["citation_stats"]["discarded"] == 1
    assert d["recommendation"] == {"decision": "Major revision", "confidence": "Medium", "justification": "x"}
    md = render_markdown(d, {})
    assert "## 3. Evidence check" in md and "downgraded" in md


FINAL = {
    "title": "Demo", "summary": "The trial claims exercise improves sleep.",
    "main_claims": [{"id": "C1", "claim": "226 of 240 participants completed the trial.",
                     "citations": [{"source": "paper.txt", "locator": "p.1", "quote": "226 (94%) completed the trial"}]}],
    "evidence_check": [{"claim_id": "C1", "verdict": "Not supported", "reproduction": "Contradicted",
                        "reported": "226 completers", "reproduced": "221 completers",
                        "explanation": "The data file has 221 rows with completed = 1.",
                        "citations": [{"source": "R1", "locator": "", "quote": "221"},
                                      {"source": "paper.txt", "locator": "p.1", "quote": "226 (94%) completed"}]}],
    "data_code_check": {"verified": [], "failed": [{"text": "Completer count does not match.",
                                                     "citations": [{"source": "R1", "locator": "", "quote": "221"}]}],
                        "could_not_run": []},
    "reporting_gaps": {"documented_problems": [], "missing_information": [{"text": "No CONSORT diagram.", "citations": []}]},
    "questions_for_authors": ["Why do 5 completers differ?"],
    "recommendation": {"decision": "Major revision", "confidence": "Medium", "justification": "Count mismatch."},
}
COUNT_CODE = "import pandas as pd\nprint(pd.read_csv('data/trial_outcomes.csv').completed.sum())"
DECISION = {"central_claims": ["C1"], "criterion": DECISION_CRITERIA[1], "confidence": "High",
            "justification": "C1 is contradicted by the data: 221 completers, not 226."}


def test_review_collection_with_mock_agent(tmp_path):
    agent = MockAgent(cfg(), script=[("run_python", {"code": COUNT_CODE, "purpose": "count completers"})], final=FINAL)
    details = review_collection(str(COL), str(tmp_path), cfg(), agent=agent)
    assert details["papers"] == 2
    d1 = json.loads((tmp_path / "dossiers" / "01_Demo_2026.json").read_text(encoding="utf-8"))
    assert d1["evidence_check"][0]["reproduction"] == "Contradicted"
    assert (tmp_path / "runs" / "01_Demo_2026" / "R1.py").exists()
    md = (tmp_path / "collection_summary.md").read_text(encoding="utf-8")
    assert "identical file" in md and "01_Demo_2026" in md and "02_Demo_2026" in md
    assert json.loads((tmp_path / "run_details.json").read_text())["versions"]["pandas"]


def test_reused_dossier_is_re_verified_with_the_current_guards_for_free(tmp_path, monkeypatch):
    # a fix to the verifier must reach dossiers that were already paid for, without a new request
    import src.dossier as dossier_mod
    from src.citations import check_citation as current

    final = json.loads(json.dumps(FINAL))
    final["evidence_check"][0]["citations"].append({"source": "R2", "locator": "", "quote": "221"})  # wrong run id

    def old_checker(cit, bundle, runs):  # the verifier before the fix: a quote cited to the wrong run was discarded
        out = current(cit, bundle, runs)
        if "run corrected" in out["note"]:
            out.update(valid=False, quote_verified=False, note="quote not found in the code or output of run R2")
        return out

    monkeypatch.setattr(dossier_mod, "check_citation", old_checker)
    review_collection(str(COL), str(tmp_path), cfg(),
                      agent=MockAgent(cfg(), script=[("run_python", {"code": COUNT_CODE})], final=final))
    path = tmp_path / "dossiers" / "01_Demo_2026.json"
    before = json.loads(path.read_text(encoding="utf-8"))
    assert before["citation_stats"]["discarded"] == 1
    monkeypatch.setattr(dossier_mod, "check_citation", current)

    class MustNotReview(MockAgent):
        def review(self, *a, **k):
            raise AssertionError("re-verifying a saved answer must not call the model")

    details = review_collection(str(COL), str(tmp_path), cfg(), agent=MustNotReview(cfg(), script=[], final=final))
    assert "01_Demo_2026" in details["reused_papers"]
    after = json.loads(path.read_text(encoding="utf-8"))
    assert after["citation_stats"]["discarded"] == 0
    assert any(c["source"] == "R1" and "run corrected from R2 to R1" in c["note"]
               for c in after["evidence_check"][0]["citations"])
    assert after["tool_calls"] == before["tool_calls"] and after["run"]["usage"] == before["run"]["usage"]


def test_resume_never_pays_twice_and_total_cap(tmp_path):
    from src.usage import price_for

    agent = MockAgent(cfg(), script=[("run_python", {"code": COUNT_CODE})], final=FINAL)
    review_collection(str(COL), str(tmp_path), cfg(), agent=agent)

    class MustNotReview(MockAgent):
        def review(self, *a, **k):
            raise AssertionError("a finished paper was reviewed (and paid) again")

    details = review_collection(str(COL), str(tmp_path), cfg(), agent=MustNotReview(cfg(), script=[], final=FINAL))
    assert sorted(details["reused_papers"]) == ["01_Demo_2026", "02_Demo_2026"] and details["papers"] == 2
    capped = review_collection(str(COL), str(tmp_path / "capped"),
                               cfg().update({"max_cost_total": 0.0}), agent=MustNotReview(cfg(), script=[], final=FINAL))
    assert capped["not_started"] == ["01_Demo_2026", "02_Demo_2026"] and capped["papers"] == 0
    assert price_for("claude-future-model")["output"] == 40.0  # unknown Claude models are never counted as free


# ------------------------------------------------------------------ Claude loop with a fake client
def _blk(**kw):
    return SimpleNamespace(**kw)


def _msg(stop, content):
    usage = SimpleNamespace(input_tokens=1000, output_tokens=200, cache_creation_input_tokens=500,
                            cache_read_input_tokens=3000)
    return SimpleNamespace(stop_reason=stop, content=content, usage=usage, model="claude-opus-5-5")


class _Stream:
    def __init__(self, msg):
        self.msg = msg

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def get_final_message(self):
        return self.msg


class _FakeMessages:
    def __init__(self, script):
        self.script, self.calls = list(script), []

    def stream(self, **kw):
        self.calls.append(json.loads(json.dumps(kw, default=lambda o: "<obj>")))
        nxt = self.script.pop(0)
        if isinstance(nxt, Exception):  # e.g. ValueError = streamed tool input that is not valid JSON
            raise nxt
        return _Stream(nxt)


def _system_notes_well_placed(messages) -> bool:
    """API rule: a system note follows a user turn and is last or followed by an assistant turn."""
    for i, m in enumerate(messages):
        if m["role"] == "system":
            if i == 0 or messages[i - 1]["role"] != "user":
                return False
            if i + 1 < len(messages) and messages[i + 1]["role"] != "assistant":
                return False
    return True


def test_fold_system_notes():
    from src.agent import _fold_system_notes

    msgs = [{"role": "user", "content": "task"}, {"role": "assistant", "content": "a"},
            {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t", "content": "x"}]},
            {"role": "system", "content": "budget low"}]
    _fold_system_notes(msgs)
    assert [m["role"] for m in msgs] == ["user", "assistant", "user"]
    assert msgs[-1]["content"][0]["type"] == "tool_result" and "budget low" in msgs[-1]["content"][-1]["text"]


def test_claude_loop_retries_malformed_tool_json_with_a_system_note(tmp_path, monkeypatch):
    pytest.importorskip("anthropic")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test-not-a-real-key")
    script = [ValueError("bad partial json"),
              _msg("end_turn", [_blk(type="text", text="DONE")]),
              ValueError("bad partial json"),
              _msg("end_turn", [_blk(type="text", text=json.dumps(FINAL))])]
    fake = _FakeMessages(script)
    agent = ClaudeAgent(cfg())
    agent.client = SimpleNamespace(messages=fake, beta=SimpleNamespace(messages=fake))
    review_collection(str(COL), str(tmp_path), cfg(), agent=agent, only=["01"])
    assert fake.calls[1]["messages"][-1]["role"] == "system"
    assert all(_system_notes_well_placed(c["messages"]) for c in fake.calls)
    d = json.loads((tmp_path / "dossiers" / "01_Demo_2026.json").read_text(encoding="utf-8"))
    assert not d.get("error")


def test_claude_agent_loop_with_fake_client(tmp_path, monkeypatch):
    pytest.importorskip("anthropic")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test-not-a-real-key")
    script = [
        _msg("tool_use", [_blk(type="thinking", thinking=""),
                          _blk(type="tool_use", id="tu1", name="run_python", input={"code": COUNT_CODE})]),
        _msg("end_turn", [_blk(type="text", text="DONE: C1 contradicted (221 vs 226).")]),
        _msg("end_turn", [_blk(type="text", text=json.dumps(FINAL))]),
        _msg("end_turn", [_blk(type="text", text=json.dumps(DECISION))]),
        _msg("end_turn", [_blk(type="text", text=json.dumps({"overview": "ok"}))]),
    ]
    fake = _FakeMessages(script)
    agent = ClaudeAgent(cfg())
    agent.client = SimpleNamespace(messages=fake, beta=SimpleNamespace(messages=fake))
    details = review_collection(str(COL), str(tmp_path), cfg(), agent=agent, only=["01"])
    first, last = fake.calls[0], fake.calls[-1]
    assert first["model"] == cfg().claude_model and first["thinking"] == {"type": "adaptive"}
    assert first["fallbacks"] == "default" and "server-side-fallback-2026-07-01" in first["betas"]
    assert first["cache_control"] == {"type": "ephemeral"}
    assert all(t.get("eager_input_streaming") for t in first["tools"])
    # same request shape in every turn (prompt cache kept): the dossier schema travels in the final message
    final = fake.calls[2]  # calls[3] = rubric decision, calls[4] = collection summary (separate requests)
    assert "format" not in first["output_config"] and "format" not in final["output_config"]
    assert "JSON schema" in json.dumps(final["messages"][-1]) and final["tools"] == first["tools"]
    assert "Decision rubric" in json.dumps(final["messages"][-1])  # the investigating agent sees the rubric too
    decision = fake.calls[3]  # one short request, no tools, API-enforced schema with the rubric's criteria
    assert "tools" not in decision and decision["output_config"]["format"]["type"] == "json_schema"
    assert decision["max_tokens"] == cfg().decision_max_tokens < first["max_tokens"]  # bounded cost
    assert "criterion" in decision["output_config"]["format"]["schema"]["properties"]
    assert "Decision rubric" in decision["system"] and "C1" in decision["messages"][0]["content"]
    assert last["output_config"]["format"]["type"] == "json_schema" and "tools" not in last and len(fake.calls) == 5
    tool_result = fake.calls[1]["messages"][2]["content"][0]
    assert tool_result["type"] == "tool_result" and "221" in tool_result["content"]
    d = json.loads((tmp_path / "dossiers" / "01_Demo_2026.json").read_text(encoding="utf-8"))
    assert d["evidence_check"][0]["reproduction"] == "Contradicted" and not d.get("error")
    assert d["recommendation"]["method"] == "rubric" and d["recommendation"]["criterion"] == DECISION["criterion"]
    assert d["agent_recommendation"]["decision"] == "Major revision"
    assert details["total"]["cost_usd"] > 0


def test_claude_needs_its_own_api_key(monkeypatch):
    pytest.importorskip("anthropic")
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setenv("ANTHROPIC_AUTH_TOKEN", "some-other-apps-token")  # e.g. set by a desktop app
    with pytest.raises(SystemExit, match="ANTHROPIC_API_KEY is not set"):
        ClaudeAgent(cfg())
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test-not-a-real-key")
    agent = ClaudeAgent(cfg())
    assert agent.client.api_key == "sk-test-not-a-real-key" and agent.client.auth_token is None


def _torch_installed(monkeypatch, installed: bool):
    import importlib.util

    real = importlib.util.find_spec
    monkeypatch.setattr(importlib.util, "find_spec",
                        lambda name, *a: (object() if installed else None) if name == "torch" else real(name, *a))


def test_auto_without_a_key_stops_at_once_where_the_local_model_cannot_run(monkeypatch):
    # a judge who forgot the key must get the key message, not a run where every paper fails on "no torch"
    from src.agent import make_agent

    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    _torch_installed(monkeypatch, False)
    with pytest.raises(SystemExit, match="ANTHROPIC_API_KEY is not set"):
        make_agent(Config())


def test_auto_without_a_key_uses_the_free_local_model_where_it_can_run(monkeypatch):
    from src import agent as agent_mod

    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setattr(agent_mod, "_local_model_problem", lambda c: None)  # torch, transformers and a GPU
    assert agent_mod.make_agent(Config()).name == "local"
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test-not-a-real-key")
    monkeypatch.setattr(agent_mod, "_local_model_problem", lambda c: "no GPU found")  # never asked with a key
    assert agent_mod.make_agent(Config()).name == "claude"


class AuthenticationError(Exception):  # same name as the anthropic SDK's 401 error
    pass


def test_bad_credentials_stop_the_whole_run(tmp_path, monkeypatch):
    pytest.importorskip("anthropic")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test-not-a-real-key")
    fake = _FakeMessages([AuthenticationError("401 Invalid bearer token")])
    agent = ClaudeAgent(cfg())
    agent.client = SimpleNamespace(messages=fake, beta=SimpleNamespace(messages=fake))
    with pytest.raises(SystemExit, match="run stopped"):
        review_collection(str(COL), str(tmp_path), cfg(), agent=agent)
    assert len(fake.calls) == 1  # no second paper, no collection summary
    assert not (tmp_path / "dossiers").exists() and not (tmp_path / "collection_summary.md").exists()


class _GrammarError(Exception):  # stands in for anthropic.BadRequestError
    pass


def test_grammar_too_large_falls_back_to_schema_in_text(tmp_path, monkeypatch):
    pytest.importorskip("anthropic")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test-not-a-real-key")
    fake = _FakeMessages([_GrammarError("400 The compiled grammar is too large, which would cause performance "
                                        "issues. Simplify your tool schemas or reduce the number of strict tools."),
                          _msg("end_turn", [_blk(type="text", text=json.dumps({"overview": "ok"}))])])
    agent = ClaudeAgent(cfg())
    agent.client = SimpleNamespace(messages=fake, beta=SimpleNamespace(messages=fake))
    agent.anthropic = SimpleNamespace(BadRequestError=_GrammarError)
    from src.usage import Usage
    out = agent.complete_json("sys", "summarise", {"type": "object"}, Usage())
    assert out == {"overview": "ok"} and agent.json_format is False
    assert "format" in fake.calls[0]["output_config"] and "format" not in fake.calls[1]["output_config"]
    assert fake.calls[1]["messages"][-1]["role"] == "system" and "JSON schema" in fake.calls[1]["messages"][-1]["content"]


# ------------------------------------------------------------------ money safety
def _paid_usage(usage, output_tokens=50_000):  # ~ $2 at Fable 5.2 prices
    usage.add("claude-fable-5-2", SimpleNamespace(input_tokens=1000, output_tokens=output_tokens,
                                                  cache_creation_input_tokens=0, cache_read_input_tokens=0))


class _PaidMock(MockAgent):
    name = "claude"  # counted against the budget like the real reviewer

    def __init__(self, *a, fail=False, **k):
        super().__init__(*a, **k)
        self.fail, self.reviewed = fail, []

    def describe(self):
        return "paid mock"

    def review(self, bundle, toolbox, usage):
        self.reviewed.append(bundle.paper_id)
        _paid_usage(usage)
        if self.fail:
            raise RuntimeError("same bug in every paper")
        return super().review(bundle, toolbox, usage)


class _FirstPaperFails(_PaidMock):
    def review(self, bundle, toolbox, usage):
        self.fail = not self.reviewed  # a bug only the first paper hits (an odd file, an API timeout)
        return super().review(bundle, toolbox, usage)


def test_by_default_a_failed_paper_does_not_stop_the_other_papers(tmp_path):
    # judges score every paper and a paper with no review scores zero: one failure must not skip the rest
    from src.review import ledger_total

    assert Config().stop_after_failed_paper is False
    agent = _FirstPaperFails(cfg(), final=FINAL)
    details = review_collection(str(COL), str(tmp_path), cfg(), agent=agent)
    assert agent.reviewed == ["01_Demo_2026", "02_Demo_2026"] and not details.get("not_started")
    first = json.loads((tmp_path / "dossiers" / "01_Demo_2026.json").read_text(encoding="utf-8"))
    second = json.loads((tmp_path / "dossiers" / "02_Demo_2026.json").read_text(encoding="utf-8"))
    assert "same bug" in first["error"] and not second.get("error")  # the failed paper is still listed
    assert 3.8 < ledger_total(tmp_path) < 4.4  # both papers' cost is recorded


def test_owner_can_stop_the_run_after_a_failed_paper_and_every_cent_is_in_the_ledger(tmp_path):
    from src.review import ledger_total

    agent = _PaidMock(cfg(), final=FINAL, fail=True)
    details = review_collection(str(COL), str(tmp_path), cfg().update({"stop_after_failed_paper": True}), agent=agent)
    assert agent.reviewed == ["01_Demo_2026"] and details["not_started"] == ["02_Demo_2026"]
    assert "failed" in details["not_started_reason"]
    assert 1.9 < ledger_total(tmp_path) < 2.2  # the failed paper's cost is recorded
    # a later run counts what was already spent: with $2 spent of a $4 budget, a $2.50-cap paper never starts
    again = _PaidMock(cfg(), final=FINAL)
    details = review_collection(str(COL), str(tmp_path), cfg().update({"budget_usd": 4.0, "max_cost_per_paper": 2.5}),
                                agent=again)
    assert again.reviewed == [] and "budget_usd" in details["not_started_reason"]


class _CostlyMock(_PaidMock):
    def review(self, bundle, toolbox, usage):
        self.reviewed.append(bundle.paper_id)
        _paid_usage(usage, output_tokens=300_000)  # ~ $12 per paper
        return MockAgent.review(self, bundle, toolbox, usage)


def test_default_caps_scale_with_the_collection_so_no_paper_is_left_out(tmp_path):
    # judges may run many papers: the defaults must never stop a run for budget, only the per-paper cap applies
    from src.review import ledger_total

    assert Config().budget_usd < 0 and Config().max_cost_total < 0  # auto
    agent = _CostlyMock(cfg(), final=FINAL)
    details = review_collection(str(COL), str(tmp_path), cfg().update({"max_cost_per_paper": 15.0}), agent=agent)
    assert agent.reviewed == ["01_Demo_2026", "02_Demo_2026"] and not details.get("not_started")
    assert 23 < ledger_total(tmp_path) < 26
    # an explicit budget is still a hard limit (the owner's own runs)
    capped = _CostlyMock(cfg(), final=FINAL)
    details = review_collection(str(COL), str(tmp_path / "own"),
                                cfg().update({"max_cost_per_paper": 15.0, "budget_usd": 20.0}), agent=capped)
    assert capped.reviewed == ["01_Demo_2026"] and details["not_started"] == ["02_Demo_2026"]


def test_parallel_papers_review_every_paper_and_record_every_cent(tmp_path):
    from src.review import ledger_total

    agent = _PaidMock(cfg(), final=FINAL)
    details = review_collection(str(COL), str(tmp_path), cfg().update({"parallel_papers": 2}), agent=agent)
    assert sorted(agent.reviewed) == ["01_Demo_2026", "02_Demo_2026"] and details["papers"] == 2
    lines = (tmp_path / "spend_ledger.jsonl").read_text(encoding="utf-8").splitlines()
    assert len([l for l in lines if "01_Demo" in l or "02_Demo" in l]) >= 2 and 3.8 < ledger_total(tmp_path) < 4.4


def test_markdown_bug_never_loses_a_paid_dossier(tmp_path, monkeypatch):
    import src.review as rv

    def broken(*a, **k):
        raise KeyError("render bug")

    monkeypatch.setattr(rv, "render_markdown", broken)
    review_collection(str(COL), str(tmp_path), cfg(), agent=_PaidMock(cfg(), final=FINAL), only=["01"])
    md = (tmp_path / "dossiers" / "01_Demo_2026.md").read_text(encoding="utf-8")
    assert "rendering failed" in md and '"evidence_check"' in md
    assert (tmp_path / "dossiers" / "01_Demo_2026.raw.json").exists()
    again = _PaidMock(cfg(), final=FINAL)
    review_collection(str(COL), str(tmp_path), cfg(), agent=again, only=["01"])
    assert again.reviewed == []  # reused, not paid again


@pytest.mark.parametrize("raw", [
    {}, [], None, "oops", {"main_claims": "C1", "evidence_check": ["x"], "questions_for_authors": "q1"},
    {"data_code_check": ["a"], "reporting_gaps": "none", "recommendation": "Accept"},
    {"main_claims": [{"id": 1, "claim": 2, "citations": [{"source": 5, "locator": None, "quote": 3}]}]},
    {"evidence_check": [{"verdict": "Yes", "reproduction": "ok", "citations": ["paper.txt p.1"]}]},
    {"data_code_check": {"verified": ["plain"], "failed": None, "could_not_run": {}}, "title": None, "summary": None},
])
def test_malformed_model_json_never_crashes_post_processing(raw):
    d = normalize_dossier(raw, load_bundle(P1), {})
    render_markdown(d, {}, {"paper_id": "x", "usage": {}})
    assert len(d["main_claims"]) <= 1  # a string is never split into one claim per character


# ------------------------------------------------------------------ rubric decision
def _dossier(repro: dict) -> dict:
    """Minimal normalized dossier: claim id -> reproduction status."""
    return {"paper_id": "01_X", "title": "X", "summary": "s",
            "main_claims": [{"id": c, "claim": f"claim {c}", "citations": []} for c in repro],
            "evidence_check": [{"claim_id": c, "verdict": "Partially supported", "reproduction": r, "reported": "",
                                "reproduced": "", "explanation": "e", "citations": []} for c, r in repro.items()],
            "data_code_check": {"verified": [], "failed": [], "could_not_run": []},
            "reporting_gaps": {"documented_problems": [], "missing_information": []},
            "questions_for_authors": [], "guards": [], "discarded_citations": [],
            "citation_stats": {"citations": 0, "valid": 0, "quote_verified": 0, "invalid": 0, "valid_pct": 0,
                               "discarded": 0},
            "recommendation": {"decision": "Minor revision", "confidence": "Medium", "justification": "agent"}}


def test_rubric_decision_comes_from_the_criterion_and_confidence_from_the_evidence():
    from src.decision import apply_decision

    d = _dossier({"C1": "Verified", "C2": "Impossible to assess", "C3": "Contradicted"})
    assert apply_decision(d, {"central_claims": ["C1", "C2"], "criterion": DECISION_CRITERIA[2],
                              "confidence": "High", "justification": "C2's test is not identified."})
    rec = d["recommendation"]
    assert rec["decision"] == "Major revision" and rec["criterion"] == DECISION_CRITERIA[2]
    assert rec["confidence"] == "Medium"  # one central claim could not be recomputed: never High
    assert rec["central_claims"] == ["C1", "C2"] and rec["method"] == "rubric"
    assert d["agent_recommendation"] == {"decision": "Minor revision", "confidence": "Medium", "justification": "agent"}

    d = _dossier({"C1": "Impossible to assess", "C2": "Verified"})
    apply_decision(d, {"central_claims": ["C1"], "criterion": "minor revision", "confidence": "High",
                       "justification": "j"})  # loose wording is mapped to the rubric's own criterion
    assert d["recommendation"]["decision"] == "Minor revision" and d["recommendation"]["confidence"] == "Low"
    assert d["recommendation"]["criterion"].startswith("Minor revision:")

    d = _dossier({"C1": "Verified", "C2": "Contradicted"})
    apply_decision(d, {"central_claims": ["C9"], "criterion": DECISION_CRITERIA[-2], "confidence": "High",
                       "justification": "j"})  # unknown ids: every claim counts as central
    assert d["recommendation"]["central_claims"] == ["C1", "C2"] and d["recommendation"]["confidence"] == "High"


def test_rubric_decision_with_no_valid_criterion_keeps_the_agents_recommendation():
    from src.decision import apply_decision

    d = _dossier({"C1": "Verified"})
    assert not apply_decision(d, {"criterion": "looks fine to me", "confidence": "High", "justification": "j"})
    assert d["recommendation"]["decision"] == "Minor revision" and "method" not in d["recommendation"]
    assert not apply_decision(d, "oops") and not apply_decision(d, None)


class _JudgingMock(_PaidMock):
    """Paid mock that also answers the rubric decision and the collection summary."""

    def __init__(self, *a, decision=None, no_review=False, **k):
        super().__init__(*a, **k)
        self.decision, self.decided, self.no_review = decision or DECISION, [], no_review

    def review(self, bundle, toolbox, usage):
        if self.no_review:
            raise AssertionError("a finished paper was investigated (and paid) again")
        return super().review(bundle, toolbox, usage)

    def complete_json(self, system, user, schema, usage, max_tokens=None):
        _paid_usage(usage, 5000)  # ~ $0.20
        if "criterion" in schema.get("properties", {}):
            self.decided.append(user)
            return json.loads(json.dumps(self.decision))
        return {"overview": "ok"}


def test_decision_step_runs_after_each_review_and_is_paid_and_rendered(tmp_path):
    from src.review import ledger_total

    agent = _JudgingMock(cfg(), script=[("run_python", {"code": COUNT_CODE, "purpose": "count"})], final=FINAL)
    review_collection(str(COL), str(tmp_path), cfg(), agent=agent, only=["01"])
    d = json.loads((tmp_path / "dossiers" / "01_Demo_2026.json").read_text(encoding="utf-8"))
    rec = d["recommendation"]
    assert rec["method"] == "rubric" and rec["decision"] == "Major revision" and rec["confidence"] == "High"
    assert len(agent.decided) == 1 and "Decision rubric" not in agent.decided[0]  # rubric is in the system prompt
    md = (tmp_path / "dossiers" / "01_Demo_2026.md").read_text(encoding="utf-8")
    assert DECISION_CRITERIA[1] in md and "Investigating agent's own recommendation" in md
    assert 2.1 < ledger_total(tmp_path) < 2.6  # review ~$2 + decision ~$0.2 + summary ~$0.2


def test_reused_dossier_gets_the_rubric_decision_without_a_new_investigation(tmp_path):
    from src.review import ledger_total

    first = _JudgingMock(cfg(), script=[("run_python", {"code": COUNT_CODE, "purpose": "count"})], final=FINAL)
    review_collection(str(COL), str(tmp_path), cfg().update({"decision_step": False}), agent=first, only=["01"])
    assert first.decided == []
    d = json.loads((tmp_path / "dossiers" / "01_Demo_2026.json").read_text(encoding="utf-8"))
    assert "method" not in d["recommendation"]
    spent = ledger_total(tmp_path)

    again = _JudgingMock(cfg(), final=FINAL, no_review=True)
    details = review_collection(str(COL), str(tmp_path), cfg(), agent=again, only=["01"])
    assert len(again.decided) == 1 and details["reused_papers"] == ["01_Demo_2026"]
    d = json.loads((tmp_path / "dossiers" / "01_Demo_2026.json").read_text(encoding="utf-8"))
    assert d["recommendation"]["method"] == "rubric" and d["tool_calls"]  # tool log kept on rewrite
    assert d["run"]["decision_usage"]["cost_usd"] > 0
    md = (tmp_path / "dossiers" / "01_Demo_2026.md").read_text(encoding="utf-8")
    assert "Appendix A" in md and "read_csv" in md and "_No analysis was run._" not in md  # runs reloaded from disk
    assert ledger_total(tmp_path) > spent
    lines = (tmp_path / "spend_ledger.jsonl").read_text(encoding="utf-8").splitlines()
    assert any(json.loads(x)["what"] == "01_Demo_2026 decision" for x in lines)

    third = _JudgingMock(cfg(), final=FINAL, no_review=True)
    review_collection(str(COL), str(tmp_path), cfg(), agent=third, only=["01"])
    assert third.decided == []  # already decided with the rubric: nothing is paid again


def test_decision_only_step_respects_the_budget(tmp_path):
    first = _JudgingMock(cfg(), script=[("run_python", {"code": COUNT_CODE})], final=FINAL)
    review_collection(str(COL), str(tmp_path), cfg().update({"decision_step": False}), agent=first, only=["01"])
    again = _JudgingMock(cfg(), final=FINAL, no_review=True)
    review_collection(str(COL), str(tmp_path), cfg().update({"budget_usd": 2.2}), agent=again, only=["01"])
    assert again.decided == []  # less than $0.50 left: the agent's recommendation is kept
    d = json.loads((tmp_path / "dossiers" / "01_Demo_2026.json").read_text(encoding="utf-8"))
    assert "method" not in d["recommendation"]


def test_saved_runs_load_back_identically(tmp_path):
    from src.agent_tools import Run
    from src.review import _load_runs, _save_runs

    runs = {"R1": Run("R1", "count", "print(1)\nprint('--- stderr ---')", "1\n--- stderr ---\n", "", 0, 0.5),
            "R2": Run("R2", "", "x", "", "Traceback\nboom", 1, 12.0),
            "R10": Run("R10", "tenth", "y", "out", "", 0, 1.0)}
    _save_runs(runs, tmp_path / "r")
    back = _load_runs(tmp_path / "r")
    assert list(back) == ["R1", "R2", "R10"]
    for rid, r in runs.items():
        b = back[rid]
        assert (b.run_id, b.purpose, b.code, b.stdout, b.stderr, b.returncode, b.seconds) == \
               (r.run_id, r.purpose, r.code, r.stdout, r.stderr, r.returncode, r.seconds), rid


def test_spend_banner_states_the_real_limit_of_the_run(tmp_path, capsys):
    # the banner once said "this run at most $2.50" with budget_usd=2: the budget, not the run cap, was the limit
    loud = cfg().update({"verbose": True, "budget_usd": 2.0, "max_cost_per_paper": 1.5})
    review_collection(str(COL), str(tmp_path), loud, agent=_PaidMock(cfg(), final=FINAL), only=["01"])
    banner = next(x for x in capsys.readouterr().out.splitlines() if x.startswith("Spend:"))
    assert "this run at most $2.00" in banner and "$2.50" not in banner
    # without a budget the run cap is the limit: $1.50 per paper + $1 for the collection summary
    review_collection(str(COL), str(tmp_path / "nobudget"), loud.update({"budget_usd": -1.0}),
                      agent=_PaidMock(cfg(), final=FINAL), only=["01"])
    banner = next(x for x in capsys.readouterr().out.splitlines() if x.startswith("Spend:"))
    assert "this run at most $2.50" in banner


# ------------------------------------------------------------------ scenarios a judge can hit (any folder, any console)
def _paper(folder: Path, readme: str = "Demo", text: str = "Abstract\nThe effect was 0.42 (p = 0.01).\n"):
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "README.md").write_text(f"# {readme}\n", encoding="utf-8")
    (folder / "paper.txt").write_text(text, encoding="utf-8")
    return folder


def test_two_papers_with_the_same_short_id_each_keep_their_own_dossier(tmp_path):
    col = tmp_path / "col"
    _paper(col / "07_Smith_2020_Alpha", "Alpha")
    _paper(col / "07_Smith_2020_Beta", "Beta")
    _paper(col / "08_Lee_2021_Gamma", "Gamma")
    ids = [b.paper_id for b in load_collection(col)]
    assert ids == ["07_Smith_2020_Alpha", "07_Smith_2020_Beta", "08_Lee_2021"]  # short ids only where unique
    review_collection(str(col), str(tmp_path / "out"), cfg(), agent=MockAgent(cfg()))
    saved = sorted(p.name for p in (tmp_path / "out" / "dossiers").glob("*.json") if not p.name.endswith(".raw.json"))
    assert saved == ["07_Smith_2020_Alpha.json", "07_Smith_2020_Beta.json", "08_Lee_2021.json"]


def test_a_paper_file_inside_a_paper_folder_is_part_of_that_paper_not_another_paper(tmp_path):
    from src.collection import find_paper_folders

    p = _paper(tmp_path / "col" / "01_Nested_2024_X")
    (p / "supplements").mkdir()
    (p / "supplements" / "paper.md").write_text("Supplementary text\n", encoding="utf-8")
    assert find_paper_folders(tmp_path / "col") == [p]
    assert load_collection(tmp_path / "col")[0].file("supplements/paper.md") is not None


def test_papers_filter_accepts_the_number_without_its_leading_zero():
    assert [b.paper_id for b in load_collection(COL, ["1"])] == ["01_Demo_2026"]


def test_a_wrong_collection_path_or_papers_filter_says_what_is_wrong(tmp_path):
    with pytest.raises(SystemExit, match="Collection folder not found"):
        review_collection(str(tmp_path / "nope"), str(tmp_path / "out"), cfg(), agent=MockAgent(cfg()))
    with pytest.raises(SystemExit, match="Papers here: 01_Demo_2026, 02_Demo_2026"):
        review_collection(str(COL), str(tmp_path / "out"), cfg(), agent=MockAgent(cfg()), only=["99"])


def test_a_typo_in_set_is_a_short_error_not_a_traceback(capsys):
    from src.review import main

    for bad in (["budget=3"], ["budget_usd"], ["max_cost_per_paper=abc"]):
        with pytest.raises(SystemExit) as e:
            main(["--collection", str(COL), "--llm", "mock", "--set", *bad])
        assert e.value.code == 2
    err = capsys.readouterr().err
    assert "Unknown config key: budget" in err and "key=value" in err and "abc" in err


def test_redirected_output_that_cannot_encode_a_paper_name_does_not_crash_the_run(tmp_path):
    # Windows: printing to a file or pipe uses cp1252, which has no Greek letters, emoji or many symbols
    import os
    import subprocess

    _paper(tmp_path / "col" / "12_\u03a9mega_2025_Greek", "\u03a9 \u2264 \U0001f9ea")
    env = {**os.environ, "PYTHONIOENCODING": "cp1252"}
    env.pop("ANTHROPIC_API_KEY", None)
    p = subprocess.run([sys.executable, "-m", "src.review", "--collection", str(tmp_path / "col"), "--out",
                        str(tmp_path / "out"), "--llm", "mock"], cwd=ROOT, env=env, capture_output=True, check=False)
    assert p.returncode == 0, p.stderr.decode("cp1252", "replace")[-800:]
    assert (tmp_path / "out" / "dossiers" / "12_\u03a9mega_2025.json").exists()


def test_local_model_that_cannot_run_here_stops_before_any_paper(monkeypatch):
    from src import agent as agent_mod

    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setattr(agent_mod, "_local_model_problem", lambda c: "no GPU found")
    with pytest.raises(SystemExit, match="--llm local cannot run here: no GPU found"):
        agent_mod.make_agent(Config().update({"review_llm": "local"}))
    with pytest.raises(SystemExit, match="ANTHROPIC_API_KEY is not set.*no GPU found"):
        agent_mod.make_agent(Config())  # auto without a key


def _fake_hf_stack(monkeypatch, bitsandbytes_installed: bool) -> dict:
    """torch/transformers stand-ins: records what from_pretrained received, so no GPU or download is needed."""
    import importlib.util
    import types

    seen = {}
    model = SimpleNamespace(eval=lambda: None)
    fake_tf = types.ModuleType("transformers")
    fake_tf.AutoTokenizer = SimpleNamespace(from_pretrained=lambda path: "tok")
    fake_tf.AutoModelForCausalLM = SimpleNamespace(from_pretrained=lambda path, **kw: seen.update(kw) or model)
    fake_tf.BitsAndBytesConfig = lambda **kw: ("4bit", kw)
    fake_torch = types.ModuleType("torch")
    fake_torch.float16 = "float16"
    fake_torch.cuda = SimpleNamespace(  # Kaggle's GPU T4 x2: 14.56 GiB each
        device_count=lambda: 2, get_device_properties=lambda i: SimpleNamespace(total_memory=15_637_086_208))
    monkeypatch.setitem(sys.modules, "transformers", fake_tf)
    monkeypatch.setitem(sys.modules, "torch", fake_torch)
    real = importlib.util.find_spec
    monkeypatch.setattr(importlib.util, "find_spec", lambda name, *a: (
        (object() if bitsandbytes_installed else None) if name == "bitsandbytes" else real(name, *a)))
    import src.models
    monkeypatch.setattr(src.models, "resolve", lambda name: name)
    return seen


def test_local_model_loads_without_4bit_when_bitsandbytes_is_missing(monkeypatch):
    # Kaggle's image dropped bitsandbytes: the 4-bit load raised ImportError and every paper ended "not evaluated".
    from src.llm import LLM

    seen = _fake_hf_stack(monkeypatch, bitsandbytes_installed=False)
    LLM(Config())._load_hf()
    assert "quantization_config" not in seen and seen["device_map"] == "auto"
    # fp16 weights (~14 GiB) spread over both GPUs with room left for the long prompts; the uneven default split
    # filled GPU 0 and the first generation ran out of CUDA memory on Kaggle
    assert seen["max_memory"] == {0: "8GiB", 1: "8GiB", "cpu": "24GiB"}


def test_local_model_keeps_4bit_when_bitsandbytes_is_installed(monkeypatch):
    from src.llm import LLM

    seen = _fake_hf_stack(monkeypatch, bitsandbytes_installed=True)
    LLM(Config())._load_hf()
    assert seen["quantization_config"][0] == "4bit" and "max_memory" not in seen  # 4-bit (~5 GiB) fits as is


def test_local_history_keeps_the_task_and_newest_steps_within_the_token_limit():
    # Kaggle T4 x2 (fp16): the local agent's history grew to ~20k tokens and generation ran out of CUDA memory
    from src.llm import fit_history

    msgs = [{"role": "user", "content": "T" * 100}]
    for i in range(5):
        msgs += [{"role": "assistant", "content": f"a{i}" + "x" * 98}, {"role": "user", "content": f"r{i}" + "y" * 98}]
    msgs.append({"role": "user", "content": "final"})

    def count(m):
        return sum(len(x["content"]) for x in m)

    assert fit_history(msgs, count, 10_000) is msgs  # fits: unchanged
    kept = fit_history(msgs, count, 600)
    assert count(kept) <= 600
    assert kept[0]["content"].startswith("T" * 100) and "removed" in kept[0]["content"]  # the task stays, with a note
    assert kept[1]["role"] == "assistant" and kept[-1]["content"] == "final"
    assert [m["content"][:2] for m in kept[1:-1]] == ["a3", "r3", "a4", "r4"]  # newest steps kept, oldest dropped
    assert msgs[0]["content"] == "T" * 100  # the caller's history is not modified


def test_local_model_prompt_is_trimmed_to_the_input_token_limit(monkeypatch):
    from src.llm import LLM

    class Tok:  # one token per character; like transformers 5, tokenize=True returns a dict (len() = its 2 keys)
        def apply_chat_template(self, msgs, tokenize=False, add_generation_prompt=True):
            text = "".join(m["content"] for m in msgs)
            return {"input_ids": list(text), "attention_mask": [1] * len(text)} if tokenize else text

        def __call__(self, text, return_tensors=None):
            return {"input_ids": list(text)}

    sent = {}
    llm = LLM(Config().update({"local_max_input_tokens": 700}))
    llm._pipe = (Tok(), None)
    monkeypatch.setattr(LLM, "_generate_hf", lambda self, msgs, n: sent.update(msgs=msgs) or "ok")
    history = [{"role": "user", "content": "T" * 100}]
    for i in range(5):
        history += [{"role": "assistant", "content": "x" * 100}, {"role": "user", "content": "y" * 100}]
    assert llm.chat_messages("S" * 50, history) == "ok"
    assert sent["msgs"][0] == {"role": "system", "content": "S" * 50}  # the system prompt is never dropped
    assert len("".join(m["content"] for m in sent["msgs"])) <= 700


def test_local_model_feeds_long_prompts_in_chunks(monkeypatch):
    # Kaggle T4 x2: attention over a whole prompt at once needs heads x tokens^2 floats (8k tokens: +6.7 GiB, out of
    # memory); in 1024-token chunks 16k tokens peaked at 8.7 GiB per GPU
    import contextlib
    import types

    from src.llm import LLM

    fake_tf = types.ModuleType("transformers")
    fake_torch = types.ModuleType("torch")
    fake_torch.no_grad = contextlib.nullcontext
    monkeypatch.setitem(sys.modules, "transformers", fake_tf)
    monkeypatch.setitem(sys.modules, "torch", fake_torch)
    seen = {}

    class Inputs(dict):
        def to(self, device):
            return self

    class Tok:
        eos_token_id = 0

        def apply_chat_template(self, msgs, tokenize=False, add_generation_prompt=True):
            return "prompt"

        def __call__(self, prompt, return_tensors=None):
            return Inputs(input_ids=SimpleNamespace(shape=(1, 3)))

        def decode(self, ids, skip_special_tokens=True):
            return "reply"

    class Model:
        device = "cuda:0"

        def generate(self, **kw):
            seen.update(kw)
            return [[0, 0, 0, 1]]

    llm = LLM(Config())
    llm._pipe = (Tok(), Model())
    fake_tf.GenerationConfig = lambda: SimpleNamespace(prefill_chunk_size=None)
    assert llm._generate_hf([{"role": "user", "content": "hi"}], 5) == "reply"
    assert seen["prefill_chunk_size"] == 1024 and seen["max_new_tokens"] == 5
    seen.clear()
    fake_tf.GenerationConfig = lambda: SimpleNamespace()  # older transformers: no chunking option, none passed
    llm._generate_hf([{"role": "user", "content": "hi"}], 5)
    assert "prefill_chunk_size" not in seen


def test_local_model_problem_names_what_is_missing(monkeypatch):
    import importlib.util

    from src.agent import _local_model_problem

    real = importlib.util.find_spec
    monkeypatch.setattr(importlib.util, "find_spec", lambda name, *a: None if name in ("torch", "transformers")
                        else real(name, *a))
    assert _local_model_problem(Config()) == "torch and transformers not installed"
    assert _local_model_problem(Config().update({"llm_backend": "openai"})) is None  # a server, nothing local


class _AlwaysFails(MockAgent):
    def review(self, bundle, toolbox, usage):
        raise RuntimeError("cannot read this paper")


class _SecondFails(MockAgent):
    def review(self, bundle, toolbox, usage):
        if bundle.paper_id.startswith("02"):
            raise RuntimeError("cannot read this paper")
        return super().review(bundle, toolbox, usage)


def test_a_run_where_no_paper_could_be_reviewed_ends_with_an_error(tmp_path, monkeypatch, capsys):
    from src import review as review_mod

    monkeypatch.setattr(review_mod, "make_agent", lambda c: _AlwaysFails(c))
    with pytest.raises(SystemExit, match="No paper was reviewed"):
        review_mod.main(["--collection", str(COL), "--out", str(tmp_path / "all"), "--set", "verbose=false"])
    details = json.loads((tmp_path / "all" / "run_details.json").read_text(encoding="utf-8"))
    assert details["failed_papers"] == ["01_Demo_2026", "02_Demo_2026"]  # outputs are still written

    monkeypatch.setattr(review_mod, "make_agent", lambda c: _SecondFails(c))
    details = review_mod.main(["--collection", str(COL), "--out", str(tmp_path / "some"), "--set", "verbose=false"])
    assert details["failed_papers"] == ["02_Demo_2026"]
    assert "Not evaluated (ended in error): 02_Demo_2026" in capsys.readouterr().out


class _PdfError(Exception):  # stands in for anthropic.BadRequestError
    pass


def test_a_pdf_the_api_cannot_read_is_replaced_by_its_text_and_the_paper_is_still_reviewed(tmp_path, monkeypatch):
    pytest.importorskip("anthropic")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test-not-a-real-key")
    folder = tmp_path / "col" / "01_Broken_2026_Pdf"
    folder.mkdir(parents=True)
    (folder / "README.md").write_text("# Broken pdf\n", encoding="utf-8")
    (folder / "paper.pdf").write_bytes(b"%PDF-1.4 not really a pdf " * 50)
    fake = _FakeMessages([_PdfError("Error code: 400 - messages.0.content.0.pdf.source.base64.data: "
                                    "The PDF specified was not valid."),
                          _msg("end_turn", [_blk(type="text", text="DONE")]),
                          _msg("end_turn", [_blk(type="text", text=json.dumps(FINAL))]),
                          _msg("end_turn", [_blk(type="text", text=json.dumps({"overview": "ok"}))])])
    agent = ClaudeAgent(cfg())
    agent.client = SimpleNamespace(messages=fake, beta=SimpleNamespace(messages=fake))
    agent.anthropic = SimpleNamespace(BadRequestError=_PdfError)
    review_collection(str(tmp_path / "col"), str(tmp_path / "out"), cfg().update({"decision_step": False}),
                      agent=agent)
    first, retry = fake.calls[0]["messages"][0]["content"], fake.calls[1]["messages"][0]["content"]
    assert first[0]["type"] == "document" and all(c["type"] != "document" for c in retry)
    assert "could not be extracted" in retry[-1]["text"] and "attached as a PDF" not in retry[-1]["text"]
    d = json.loads((tmp_path / "out" / "dossiers" / "01_Broken_2026.json").read_text(encoding="utf-8"))
    assert not d.get("error")


def test_text_files_in_other_encodings_are_read_and_cited_as_text(tmp_path):
    # Windows/Excel exports: cp1252 ("año"), UTF-16 with BOM ("Unicode text"); utf-8 replaced them with garbage
    from src.citations import check_citation

    p = _paper(tmp_path / "01_Enc_2026_X")
    (p / "data").mkdir()
    (p / "data" / "latin.csv").write_bytes("año,größe\n1,2\n".encode("cp1252"))
    (p / "data" / "unicode.txt").write_text("a\tb\n1\t2\n", encoding="utf-16")
    b = load_bundle(p)
    tb = Toolbox(b, cfg())
    text, err = tb.call("read_file", {"path": "data/latin.csv"})
    assert not err and "año,größe" in text
    text, err = tb.call("read_file", {"path": "data/unicode.txt"})
    assert not err and "a\tb" in text and "\x00" not in text
    listing = tb.call("list_files", {})[0]
    assert "columns: año, größe" in listing and "encoding='cp1252'" in listing  # the model can load it in pandas
    ok = check_citation({"source": "data/latin.csv", "locator": "L1", "quote": "año,größe"}, b, {})
    assert ok["valid"] and ok["quote_verified"]


class InternalServerError(Exception):  # same names as the anthropic SDK's 5xx errors
    pass


class OverloadedError(InternalServerError):
    pass


class NotFoundError(Exception):  # a 404 (e.g. a mistyped model id) is not transient
    pass


def test_a_transient_api_error_in_the_middle_of_a_review_is_retried_not_fatal(tmp_path, monkeypatch):
    pytest.importorskip("anthropic")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test-not-a-real-key")
    fake = _FakeMessages([OverloadedError("{'type': 'error', 'error': {'type': 'overloaded_error'}}"),
                          _msg("end_turn", [_blk(type="text", text="DONE")]),
                          _msg("end_turn", [_blk(type="text", text=json.dumps(FINAL))]),
                          _msg("end_turn", [_blk(type="text", text=json.dumps({"overview": "ok"}))])])
    agent = ClaudeAgent(cfg())
    agent.client = SimpleNamespace(messages=fake, beta=SimpleNamespace(messages=fake))
    waits = []
    agent._sleep = waits.append
    review_collection(str(COL), str(tmp_path), cfg().update({"decision_step": False}), agent=agent, only=["01"])
    d = json.loads((tmp_path / "dossiers" / "01_Demo_2026.json").read_text(encoding="utf-8"))
    assert not d.get("error") and len(fake.calls) == 4 and len(waits) == 1

    fake = _FakeMessages([NotFoundError("model: claude-fable-9 not found")] * 3)
    agent.client = SimpleNamespace(messages=fake, beta=SimpleNamespace(messages=fake))
    review_collection(str(COL), str(tmp_path / "b"), cfg().update({"decision_step": False}), agent=agent, only=["01"])
    d = json.loads((tmp_path / "b" / "dossiers" / "01_Demo_2026.json").read_text(encoding="utf-8"))
    assert "not found" in d["error"] and len(fake.calls) == 1 and len(waits) == 1  # not retried


def test_a_run_where_the_budget_lets_no_paper_start_ends_with_an_error(tmp_path, monkeypatch):
    from src import review as review_mod

    monkeypatch.setattr(review_mod, "make_agent", lambda c: _PaidMock(c, final=FINAL))
    with pytest.raises(SystemExit, match="No paper was reviewed.*budget_usd"):
        review_mod.main(["--collection", str(COL), "--out", str(tmp_path), "--set", "budget_usd=1", "verbose=false"])
