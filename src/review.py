"""Review a whole collection: one dossier per paper + a collection summary + run details.

  python -m src.review --collection path/to/AI_Robotix_Hackathon_Papers --out outputs
  python -m src.review --collection ... --llm local            # free local model (Qwen) instead of Claude
  python -m src.review --collection ... --papers 01 03         # only some papers
  python -m src.review --collection ... --set claude_effort=medium agent_max_turns=20

Outputs (in --out):
  dossiers/<paper_id>.md / .json   review dossier per paper
  runs/<paper_id>/R<n>.py / .txt   every analysis the agent ran (code + output)
  collection_summary.md / .json
  run_details.json                 models, versions, tokens, cost and time
"""
from __future__ import annotations

import argparse
import json
import platform
import re
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from importlib import metadata
from pathlib import Path

from .agent import ReviewDeclined, make_agent
from .agent_tools import Run, Toolbox
from .collection import find_paper_folders, load_collection, read_root_docs, unique_ids
from .collection_summary import render_collection_md, summarize_collection
from .config import Config, parse_overrides
from .decision import apply_decision, decide, has_rubric_decision
from .dossier import failed_dossier, normalize_dossier, render_markdown
from .usage import Usage

DEPENDENCIES = ["anthropic", "pdfplumber", "pandas", "numpy", "scipy", "statsmodels", "scikit-learn",
                "openpyxl", "xlrd", "rdata", "transformers", "torch"]


def _versions() -> dict:
    out = {"python": platform.python_version()}
    for name in DEPENDENCIES:
        try:
            out[name] = metadata.version(name)
        except metadata.PackageNotFoundError:
            pass
    return out


def _save_runs(runs: dict, folder: Path):
    folder.mkdir(parents=True, exist_ok=True)
    for rid, r in runs.items():
        (folder / f"{rid}.py").write_text(f"# {r.purpose}\n{r.code}", encoding="utf-8")
        (folder / f"{rid}.txt").write_text(f"exit code: {r.returncode}  ({r.seconds}s)\n--- stdout ---\n{r.stdout}"
                                           f"\n--- stderr ---\n{r.stderr}", encoding="utf-8")


def _load_runs(folder: Path) -> dict:
    """The runs written by _save_runs, read back (to re-render a reused dossier with its Appendix A)."""
    runs = {}
    files = sorted(folder.glob("R*.py"), key=lambda p: int(p.stem[1:]) if p.stem[1:].isdigit() else 10 ** 9)
    for py in files:
        try:
            head, _, code = py.read_text(encoding="utf-8").partition("\n")
            txt = py.with_suffix(".txt").read_text(encoding="utf-8")
        except OSError:
            continue
        first, _, rest = txt.partition("\n")
        m = re.match(r"exit code: (-?\d+)\s+\(([\d.]+)s\)", first)
        body = rest.removeprefix("--- stdout ---\n")
        stdout, sep, stderr = body.rpartition("\n--- stderr ---\n")
        if not sep:  # truncated file: keep what is there as output
            stdout, stderr = body, ""
        runs[py.stem] = Run(py.stem, head[2:] if head.startswith("# ") else head.lstrip("#"), code, stdout, stderr,
                            int(m.group(1)) if m else -1, float(m.group(2)) if m else 0.0)
    return runs


FATAL_API_ERRORS = {"AuthenticationError", "PermissionDeniedError"}  # anthropic SDK exception names (401 / 403)


def _stops_the_run(e: Exception) -> bool:
    """Errors that would fail every paper the same way: invalid credentials or no credit left."""
    return type(e).__name__ in FATAL_API_ERRORS or "credit balance" in str(e).lower()


LEDGER = "spend_ledger.jsonl"  # one line per paid step, kept across runs: the budget counts every run, not one
_LEDGER_LOCK = threading.Lock()


def budget(cfg: Config) -> float:
    """Budget across runs; budget_usd < 0 means none (only the per-paper and per-run caps apply)."""
    return cfg.budget_usd if cfg.budget_usd >= 0 else float("inf")


def run_cap(cfg: Config, n_papers: int) -> float:
    """Spend cap for one invocation; max_cost_total < 0 = every paper's cap plus $1 for the summary."""
    return cfg.max_cost_total if cfg.max_cost_total >= 0 else cfg.max_cost_per_paper * n_papers + 1.0


def ledger_total(out: Path) -> float:
    try:
        lines = (out / LEDGER).read_text(encoding="utf-8").splitlines()
    except OSError:
        return 0.0
    total = 0.0
    for line in lines:
        try:
            total += float(json.loads(line).get("cost_usd", 0))
        except (ValueError, AttributeError, TypeError):
            continue
    return total


def ledger_add(out: Path, what: str, usage: Usage, status: str):
    if usage.cost_usd <= 0:
        return
    entry = {"time": time.strftime("%Y-%m-%d %H:%M:%S"), "what": what, "models": usage.models,
             "cost_usd": round(usage.cost_usd, 4), "status": status[:300]}
    try:
        out.mkdir(parents=True, exist_ok=True)
        with _LEDGER_LOCK, (out / LEDGER).open("a", encoding="utf-8") as f:  # papers in parallel share the file
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except OSError as e:
        print(f"[ledger] could not record ${usage.cost_usd:.2f} for {what}: {e}", flush=True)


def _markdown(d: dict, runs: dict, meta: dict) -> str:
    """The dossier is already paid for: a rendering bug must not lose it (or make the next run pay again)."""
    try:
        return render_markdown(d, runs, meta)
    except Exception as e:  # the paid dossier is kept as raw JSON instead  # noqa: BLE001
        print(f"[{meta.get('paper_id')}] markdown rendering failed ({type(e).__name__}: {e}); writing raw JSON",
              flush=True)
        return (f"# {d.get('title') or meta.get('paper_id')}\n\n(Markdown rendering failed: {type(e).__name__}: {e}. "
                f"The full dossier is below and in the .json file.)\n\n```json\n"
                f"{json.dumps(d, indent=1, ensure_ascii=False)}\n```\n")


def _load_done(out: Path, bundle, reviewer: str) -> tuple[dict, dict, Usage] | None:
    """An earlier dossier for this paper made by the same reviewer without error, or None."""
    path = out / "dossiers" / f"{bundle.paper_id}.json"
    try:
        saved = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    meta = saved.get("run") or {}
    if saved.get("error") or meta.get("reviewer") != reviewer or not (out / "dossiers" / f"{bundle.paper_id}.md").exists():
        return None
    d = {k: v for k, v in saved.items() if k not in ("run", "tool_calls")}
    return d, {**meta, "reused": True}, Usage.from_dict(meta.get("usage") or {})


def _write_paper(out: Path, d: dict, meta: dict, tool_calls: list, runs: dict, save_runs: bool = True):
    (out / "dossiers").mkdir(parents=True, exist_ok=True)
    (out / "dossiers" / f"{d['paper_id']}.json").write_text(
        json.dumps({**d, "run": meta, "tool_calls": tool_calls}, indent=1, ensure_ascii=False), encoding="utf-8")
    if save_runs:
        _save_runs(runs, out / "runs" / d["paper_id"])
    (out / "dossiers" / f"{d['paper_id']}.md").write_text(_markdown(d, runs, meta), encoding="utf-8")


DECISION_MIN_BUDGET = 0.5  # USD left (budget_usd) needed to pay for a decision-only request on a reused dossier


def _decision_step(d: dict, agent, cfg: Config, usage: Usage) -> bool:
    """Rubric decision on a finished dossier (one short request). On failure the agent's own recommendation stays."""
    if d.get("error") or not cfg.decision_step or not hasattr(agent, "complete_json"):
        return False
    try:
        return decide(d, agent, usage, cfg.dossier_language, cfg.decision_max_tokens)
    except Exception as e:
        if _stops_the_run(e):
            raise SystemExit(f"[{d['paper_id']}] run stopped during the decision step (the dossier is saved): "
                             f"{type(e).__name__}: {e}") from e
        print(f"[{d['paper_id']}] rubric decision failed ({type(e).__name__}: {e}); keeping the agent's "
              "recommendation", flush=True)
        return False


def _decision_note(d: dict) -> str:
    rec, before = d["recommendation"], d.get("agent_recommendation") or {}
    if rec.get("method") != "rubric":
        return f"decision={rec['decision']} ({rec['confidence']}, agent)"
    changed = "" if before.get("decision") == rec["decision"] else f", agent said {before.get('decision')}"
    return f"decision={rec['decision']} ({rec['confidence']}{changed})"


def review_paper(bundle, agent, cfg: Config, out: Path) -> tuple[dict, dict, Usage]:
    usage, toolbox = Usage(), Toolbox(bundle, cfg)
    t0 = time.time()
    status = "stopped"
    if cfg.verbose:
        print(f"[{bundle.paper_id}] reviewing ({len(bundle.files)} files, {bundle.n_pages} pages) ...", flush=True)
    try:
        try:
            raw = agent.review(bundle, toolbox, usage)
            (out / "dossiers").mkdir(parents=True, exist_ok=True)  # the paid answer is kept before any processing
            (out / "dossiers" / f"{bundle.paper_id}.raw.json").write_text(
                json.dumps(raw, indent=1, ensure_ascii=False), encoding="utf-8")
            d = normalize_dossier(raw, bundle, toolbox.runs)
        except ReviewDeclined as e:
            d = failed_dossier(bundle, f"model declined the request ({e})")
        except Exception as e:  # one paper failing must not lose the others ...
            if _stops_the_run(e):  # ... but a bad key or an empty balance fails every paper: stop at once
                raise SystemExit(f"[{bundle.paper_id}] run stopped, nothing more is sent to the API: "
                                 f"{type(e).__name__}: {e}") from e
            d = failed_dossier(bundle, f"{type(e).__name__}: {e}")

        def meta_now() -> dict:
            return {"paper_id": bundle.paper_id, "reviewer": agent.describe(), "usage": usage.to_dict(),
                    "tool_calls": len(toolbox.calls), "analysis_runs": len(toolbox.runs),
                    "seconds": round(time.time() - t0, 1)}

        meta = meta_now()
        try:  # written before the decision step: a failure there can never lose the paid investigation
            _write_paper(out, d, meta, toolbox.calls, toolbox.runs)
            if _decision_step(d, agent, cfg, usage):
                meta = meta_now()
                _write_paper(out, d, meta, toolbox.calls, toolbox.runs, save_runs=False)
        except SystemExit:
            raise
        except Exception as e:  # keep going: the JSON/runs written so far stay on disk  # noqa: BLE001
            print(f"[{bundle.paper_id}] could not write all outputs: {type(e).__name__}: {e}", flush=True)
            d.setdefault("error", f"output writing failed: {type(e).__name__}: {e}")
        status = f"error: {d['error']}" if d.get("error") else "ok"
    finally:
        toolbox.cleanup()
        ledger_add(out, bundle.paper_id, usage, status)  # also when the run stops: every paid cent is counted
    if cfg.verbose:
        ev = d["evidence_check"]
        print(f"[{bundle.paper_id}] done in {meta['seconds']}s | ${usage.cost_usd:.2f} | claims={len(ev)} | "
              f"verified={sum(e['reproduction'] == 'Verified' for e in ev)} | "
              f"contradicted={sum(e['reproduction'] == 'Contradicted' for e in ev)} | "
              f"citations ok={d['citation_stats']['valid']} discarded={d['citation_stats']['discarded']} | "
              + (f"ERROR: {d['error']}" if d.get("error") else _decision_note(d)), flush=True)
    return d, meta, usage


def _reverify_reused(done: tuple[dict, dict, Usage], bundle, out: Path):
    """Run the CURRENT deterministic guards (citation checks, verdict downgrades) again on the model's saved answer
    (<paper>.raw.json) and the saved runs. A fix to the verifier then reaches dossiers that were already paid for,
    with no new request. A rubric decision already made is re-applied to the re-verified evidence (its confidence
    can only stay or go down)."""
    d, meta, used = done
    pid = bundle.paper_id
    try:
        raw = json.loads((out / "dossiers" / f"{pid}.raw.json").read_text(encoding="utf-8"))
        runs = _load_runs(out / "runs" / pid)
        new = normalize_dossier(raw, bundle, runs)
        if has_rubric_decision(d):
            r = d["recommendation"]
            if not apply_decision(new, {k: r.get(k) for k in ("criterion", "central_claims", "confidence",
                                                               "justification")}):
                return done
        if new == d:
            return done
        saved = json.loads((out / "dossiers" / f"{pid}.json").read_text(encoding="utf-8"))
        _write_paper(out, new, {k: v for k, v in meta.items() if k != "reused"}, saved.get("tool_calls") or [], runs,
                     save_runs=False)
    except (OSError, ValueError, KeyError, TypeError) as e:  # no saved answer (older run) or unreadable: keep as is
        if not isinstance(e, FileNotFoundError):
            print(f"[{pid}] could not re-verify the saved dossier: {type(e).__name__}: {e}", flush=True)
        return done
    a, b = d.get("citation_stats") or {}, new.get("citation_stats") or {}
    print(f"[{pid}] re-verified with the current guards (no API call): valid citations {a.get('valid')} -> "
          f"{b.get('valid')}, discarded {a.get('discarded')} -> {b.get('discarded')}", flush=True)
    return new, meta, used


def _redecide_reused(done: tuple[dict, dict, Usage], agent, cfg: Config, out: Path, paid: bool):
    """A reused dossier made before the rubric existed gets the rubric decision alone: the investigation is not
    repeated or paid again, only one short request."""
    d, meta, _used = done
    if has_rubric_decision(d) or not cfg.decision_step or not hasattr(agent, "complete_json"):
        return done
    pid = d["paper_id"]
    left = budget(cfg) - ledger_total(out)
    if paid and left < DECISION_MIN_BUDGET:
        print(f"[{pid}] rubric decision skipped: only ${left:.2f} of budget_usd left; keeping the agent's "
              "recommendation", flush=True)
        return done
    dec_usage, status = Usage(), "stopped"
    try:
        if not _decision_step(d, agent, cfg, dec_usage):
            status = "decision failed"
            return done
        status = "ok"
    finally:
        ledger_add(out, f"{pid} decision", dec_usage, status)
    total = Usage.from_dict(meta.get("usage") or {})
    total.merge(dec_usage)
    meta = {**meta, "usage": {**total.to_dict(), "seconds": (meta.get("usage") or {}).get("seconds", 0)},
            "decision_usage": dec_usage.to_dict()}
    saved_meta = {k: v for k, v in meta.items() if k != "reused"}
    try:
        saved = json.loads((out / "dossiers" / f"{pid}.json").read_text(encoding="utf-8"))
        _write_paper(out, d, saved_meta, saved.get("tool_calls") or [], _load_runs(out / "runs" / pid),
                     save_runs=False)
    except Exception as e:  # rewriting is best effort: the run goes on  # noqa: BLE001
        print(f"[{pid}] could not rewrite the dossier after the decision: {type(e).__name__}: {e}", flush=True)
    if cfg.verbose:
        print(f"[{pid}] rubric decision on the reused dossier | ${dec_usage.cost_usd:.2f} | {_decision_note(d)}",
              flush=True)
    return d, meta, total


def review_collection(collection: str, out_dir: str = "outputs", cfg: Config | None = None, agent=None,
                      only: list[str] | None = None) -> dict:
    cfg = cfg or Config()
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    bundles = load_collection(collection, only)
    if not bundles:
        if not Path(collection).exists():
            raise SystemExit(f"Collection folder not found: {collection}")
        here = unique_ids(find_paper_folders(collection)) if only else []  # ids only: no PDF is parsed
        if here:
            raise SystemExit(f"No paper matches --papers {' '.join(only)}. Papers here: {', '.join(here)}")
        raise SystemExit(f"No paper folders (with paper.pdf) found under {collection}")
    agent = agent or make_agent(cfg)
    if cfg.verbose:
        print(f"Reviewer: {agent.describe()} | papers: {len(bundles)}", flush=True)

    reviewer = agent.describe()
    done = {b.paper_id: _load_done(out, b, reviewer) for b in bundles} if cfg.resume else {}
    reused = [pid for pid, r in done.items() if r]
    if reused and cfg.verbose:
        print(f"Reusing earlier dossiers (same model, no error; nothing is paid again): {', '.join(reused)}", flush=True)

    def one(b):
        if done.get(b.paper_id):  # reused: at most one short decision request, never a new investigation
            return _redecide_reused(_reverify_reused(done[b.paper_id], b, out), agent, cfg, out, paid)
        return review_paper(b, agent, cfg, out)

    paid = getattr(agent, "name", "") == "claude"  # the local and mock reviewers cost nothing
    spent_before = ledger_total(out)
    if paid and cfg.verbose:
        limit = f"of ${cfg.budget_usd:.2f} " if cfg.budget_usd >= 0 else ""
        at_most = max(0.0, min(run_cap(cfg, len(bundles)), budget(cfg) - spent_before))  # whichever binds first
        print(f"Spend: ${spent_before:.2f} {limit}already spent in earlier runs ({out / LEDGER}); cap per paper "
              f"${cfg.max_cost_per_paper:.2f}, this run at most ${at_most:.2f}.", flush=True)

    def budget_stop() -> str | None:
        left = budget(cfg) - ledger_total(out)
        if paid and left < cfg.max_cost_per_paper:
            return f"budget_usd=${cfg.budget_usd:.2f}: only ${left:.2f} left, less than one paper's cap"
        return None

    new = [b for b in bundles if b.paper_id not in reused]
    parallel = cfg.parallel_papers > 1 and getattr(agent, "name", "") != "local"  # one local model = one at a time
    if cfg.parallel_papers > 1 and not parallel:
        print("parallel_papers ignored: the local model runs one paper at a time", flush=True)
    if parallel and paid and min(budget(cfg) - spent_before, run_cap(cfg, len(bundles))) < cfg.max_cost_per_paper * len(new):
        print("parallel_papers ignored: the budget left does not cover every paper's cap; running one at a time",
              flush=True)
        parallel = False
    results, kept, skipped, stop = [], [], [], None
    if parallel:  # per-paper caps still apply; the budget was checked for all papers above
        with ThreadPoolExecutor(cfg.parallel_papers) as pool:
            results, kept = list(pool.map(one, bundles)), list(bundles)
    else:
        spent = 0.0
        for b in bundles:
            if b.paper_id not in reused:
                stop = stop or budget_stop() or (
                    f"max_cost_total=${run_cap(cfg, len(bundles)):.2f} reached in this run"
                    if spent >= run_cap(cfg, len(bundles)) else None)
                if stop:
                    skipped.append(b.paper_id)
                    continue
            r = one(b)
            if b.paper_id not in reused:
                spent += r[2].cost_usd
                if r[0].get("error") and cfg.stop_after_failed_paper:  # the same bug would fail the next papers too
                    stop = f"paper {b.paper_id} failed ({r[0]['error'][:120]}); fix it before paying for more papers"
            results.append(r)
            kept.append(b)
    if skipped:
        print(f"Not started: {', '.join(skipped)}. Reason: {stop}. Finished papers are reused next time, "
              "never paid twice.", flush=True)
    dossiers = [r[0] for r in results]
    failed = [d["paper_id"] for d in dossiers if d.get("error")]
    if failed:  # always said, also with verbose off: a paper with no review scores zero
        print(f"Not evaluated (ended in error): {', '.join(failed)}. Run the same command again to retry only "
              "these (finished papers are reused, never paid twice).", flush=True)

    total = Usage()
    for _, _, u in results:
        total.merge(u)
    summary_usage = Usage()
    # no model call to summarise only failed papers, or when the budget is nearly gone
    use_model = any(not d.get("error") for d in dossiers) and (not paid or budget(cfg) - ledger_total(out) >= 0.5)
    summary = summarize_collection(dossiers, kept, agent if use_model else None, summary_usage, cfg,
                                   read_root_docs(collection))
    ledger_add(out, "collection_summary", summary_usage, "ok")
    total.merge(summary_usage)
    total.started = t0

    details = {
        "reviewer": reviewer,
        "papers": len(kept),
        "reused_papers": reused,
        "failed_papers": failed,
        "not_started": skipped,
        "not_started_reason": stop if skipped else None,
        "spent_all_runs_usd": round(ledger_total(out), 4),
        "config": {k: getattr(cfg, k) for k in ("claude_model", "claude_effort", "claude_fallbacks", "claude_send_pdf",
                                                "claude_structured_final", "decision_step", "agent_max_turns",
                                                "max_cost_per_paper",
                                                "max_cost_total", "budget_usd", "stop_after_failed_paper", "resume",
                                                "run_timeout", "dossier_language", "review_llm", "llm_model")},
        "per_paper": [r[1] for r in results],
        "review_seconds_all_papers": round(sum(r[1].get("seconds", 0) for r in results), 1),
        "collection_summary_usage": summary_usage.to_dict(),
        "total": total.to_dict(),
        "versions": _versions(),
        "evidence_policy": "only files of the supplied collection; no web search or external retrieval",
    }
    (out / "collection_summary.json").write_text(json.dumps(summary, indent=1, ensure_ascii=False), encoding="utf-8")
    (out / "collection_summary.md").write_text(render_collection_md(summary, dossiers, details), encoding="utf-8")
    (out / "run_details.json").write_text(json.dumps(details, indent=1, ensure_ascii=False), encoding="utf-8")
    if cfg.verbose:
        t = details["total"]
        print(f"\nCollection done: {len(kept)} papers | {t['seconds']}s | ${t['cost_usd']} (incl. reused papers) | "
              f"outputs in {out}/")
    return details


def main(argv=None):
    ap = argparse.ArgumentParser(description="AI reviewer: reproduce each paper's analysis and write review dossiers.")
    ap.add_argument("--collection", required=True, help="Folder with one sub-folder per paper (paper.pdf, data/, ...)")
    ap.add_argument("--out", default="outputs")
    ap.add_argument("--llm", choices=["auto", "claude", "local", "mock"], default=None,
                    help="auto = Claude if ANTHROPIC_API_KEY is set, else the local model where it can run (GPU)")
    ap.add_argument("--papers", nargs="*", help="Only these papers (folder prefix or number, e.g. 01 03)")
    ap.add_argument("--set", nargs="*", default=[], help="Config overrides key=value")
    args = ap.parse_args(argv)
    try:
        cfg = Config().update(parse_overrides(args.set))
    except (KeyError, ValueError) as e:  # a typo in --set: one line, not a traceback
        ap.error(f"--set: {e.args[0] if e.args else e}")
    if args.llm:
        cfg.review_llm = args.llm
    _safe_console()
    details = review_collection(args.collection, args.out, cfg, only=args.papers)
    if details["papers"] == len(details["failed_papers"]):  # no usable dossier at all: say so, exit with an error
        why = (f"all {details['papers']} ended in error (see the messages above)" if details["papers"] else
               f"none could start: {details['not_started_reason']}")
        raise SystemExit(f"No paper was reviewed: {why}. Outputs: {args.out}")
    return details


def _safe_console():
    """Printing never stops a run. A Windows console redirected to a file or pipe encodes as cp1252, which has no
    Greek letters, emoji or many symbols: a paper name or an error message with one would crash the whole run."""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="backslashreplace")
        except (AttributeError, ValueError, OSError):  # not a text stream that can be reconfigured: leave it
            pass


if __name__ == "__main__":
    main()
