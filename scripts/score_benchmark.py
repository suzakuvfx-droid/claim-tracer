"""Score the reviewer's dossiers on the synthetic benchmark against its answer key.

  python scripts/score_benchmark.py --out outputs/benchmark [--key data/benchmark_key.json]
  -> <out>/benchmark_score.md and .json

A planted error counts as found when one of its signature numbers (the wrong value as printed, or the value the
data really give) appears in something the dossier FLAGS: a claim marked Contradicted / Not supported / Partially
supported, a documented problem, or a failed data/code check. Flags that match no planted error are listed as
"unexplained" for a human to read (they are either false alarms or real extra findings). The control paper has no
planted error, so any flag there is a false-alarm candidate.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.collection import short_id  # noqa: E402

FLAG_VERDICTS = {"Not supported", "Partially supported"}


def flags(d: dict) -> list[str]:
    """Every statement the dossier raises as a problem, as plain text."""
    out = []
    for e in d.get("evidence_check", []):
        if e.get("reproduction") == "Contradicted" or e.get("verdict") in FLAG_VERDICTS:
            out.append(f"{e.get('claim_id')}: reported {e.get('reported')} | reproduced {e.get('reproduced')} | "
                       f"{e.get('explanation')}")
    for it in d.get("reporting_gaps", {}).get("documented_problems", []):
        out.append(it.get("text", ""))
    for it in d.get("data_code_check", {}).get("failed", []):
        out.append(it.get("text", ""))
    return out


def score_paper(entry: dict, d: dict | None, usage: dict | None = None) -> dict:
    if d is None:
        return {"paper": entry["folder"], "missing": True}
    raised = flags(d)
    found, explained = [], set()
    for err in entry["planted_errors"]:
        hits = [i for i, f in enumerate(raised) if any(s in f for s in err["signatures"])]
        explained.update(hits)
        found.append({"id": err["id"], "found": bool(hits), "description": err["description"]})
    decision = d.get("recommendation", {}).get("decision")
    return {"paper": d.get("paper_id"), "field": entry["field"], "format": entry["format"],
            "planted": len(entry["planted_errors"]), "found": sum(f["found"] for f in found), "errors": found,
            "unexplained_flags": [f for i, f in enumerate(raised) if i not in explained],
            "decision": decision, "expected_decision": entry["expected_decision"],
            "decision_ok": decision in entry["expected_decision"],
            "cost_usd": (usage or {}).get("cost_usd"), "seconds": (usage or {}).get("seconds")}


def score(out: Path, key: Path) -> dict:
    out, key = Path(out), Path(key)
    entries = json.loads(key.read_text(encoding="utf-8"))["papers"]
    usage = {}
    details = out / "run_details.json"
    if details.exists():
        for p in json.loads(details.read_text(encoding="utf-8")).get("per_paper", []):
            u = dict(p.get("usage") or {})
            dec = p.get("decision_usage") or {}
            u["cost_usd"] = round((u.get("cost_usd") or 0) + (dec.get("cost_usd") or 0), 4)
            u["seconds"] = round((u.get("seconds") or 0) + (dec.get("seconds") or 0), 1)
            usage[p["paper_id"]] = u
    rows = []
    for e in entries:
        pid = short_id(e["folder"])
        f = out / "dossiers" / f"{pid}.json"
        d = json.loads(f.read_text(encoding="utf-8")) if f.exists() else None
        rows.append(score_paper(e, d, usage.get(pid)))
    done = [r for r in rows if not r.get("missing")]
    planted = sum(r["planted"] for r in done)
    control = [r for r in done if r["planted"] == 0]
    total = {"papers_scored": len(done), "planted_errors": planted, "found": sum(r["found"] for r in done),
             "recall": round(sum(r["found"] for r in done) / planted, 3) if planted else None,
             "control_false_alarm_candidates": sum(len(r["unexplained_flags"]) for r in control),
             "decisions_as_expected": sum(r["decision_ok"] for r in done)}
    return {"total": total, "papers": rows}


def render(result: dict) -> str:
    t = result["total"]
    L = ["# Benchmark score (synthetic papers with planted errors)", "",
         f"**Planted errors found: {t['found']} of {t['planted_errors']}** · decisions as expected: "
         f"{t['decisions_as_expected']} of {t['papers_scored']} · flags on the error-free control paper: "
         f"{t['control_false_alarm_candidates']}", "",
         "| Paper | Field | Data format | Planted errors found | Other flags | Decision (expected) | Cost | Time |",
         "|---|---|---|---|---|---|---|---|"]
    for r in result["papers"]:
        if r.get("missing"):
            L.append(f"| {r['paper']} | | | not reviewed | | | | |")
            continue
        cost = f"${r['cost_usd']:.2f}" if r.get("cost_usd") is not None else "-"
        secs = f"{r['seconds']:.0f} s" if r.get("seconds") is not None else "-"
        L.append(f"| {r['paper']} | {r['field']} | {r['format']} | {r['found']} / {r['planted']} | "
                 f"{len(r['unexplained_flags'])} | {r['decision']} ({' or '.join(r['expected_decision'])}) | "
                 f"{cost} | {secs} |")
    L += ["", "## Planted errors"]
    for r in result["papers"]:
        for e in r.get("errors", []):
            L.append(f"- {'found' if e['found'] else 'missed'}: **{e['id']}** {e['description']}")
    L += ["", "## Other flags (read by hand: false alarm or real extra finding)"]
    for r in result["papers"]:
        for f in r.get("unexplained_flags", []):
            L.append(f"- {r['paper']}: {f[:400]}")
    return "\n".join(L) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="outputs/benchmark")
    ap.add_argument("--key", default=str(ROOT / "data" / "benchmark_key.json"))
    a = ap.parse_args(argv)
    result = score(Path(a.out), Path(a.key))
    (Path(a.out) / "benchmark_score.json").write_text(json.dumps(result, indent=1, ensure_ascii=False),
                                                      encoding="utf-8")
    md = render(result)
    (Path(a.out) / "benchmark_score.md").write_text(md, encoding="utf-8")
    print(md)
    return result


if __name__ == "__main__":
    main()
