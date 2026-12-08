"""Turn the agent's raw JSON into a checked dossier, then render it as Markdown.

Deterministic guards (they run after the model, so the model cannot skip them):
  1. every citation is checked against the files (citations.check_citation); invalid ones are removed from the
     review and listed in an appendix;
  2. a verdict other than "Cannot be assessed" with no valid citation is downgraded to "Cannot be assessed";
  3. a reproduction marked Verified/Contradicted must cite an analysis run or a data/supplement file,
     otherwise it becomes "Impossible to assess";
  4. every main claim gets an evidence-check entry; the summary is capped at 150 words.
"""
from __future__ import annotations

import json
import re

from .citations import check_citation, citation_stats
from .statcheck import check_bundle
from .prompts import CONFIDENCE, DECISIONS

RUN_ID = re.compile(r"R\d+")


def _cid(v) -> str:
    """'c1', ' C1 ' -> 'C1' so evidence entries always match their claim."""
    return re.sub(r"\s+", "", str(v or "")).upper()


def _fence(text: str, lang: str = "") -> list[str]:
    """Code fence longer than any backtick run inside the text, so outputs cannot break the Markdown."""
    ticks = "`" * max(3, max((len(m) for m in re.findall(r"`+", text)), default=0) + 1)
    return [ticks + lang, text, ticks]


def _norm_verdict(v) -> str:
    s = str(v or "").strip().lower()
    if s.startswith("partial"):
        return "Partially supported"
    if s.startswith(("not supported", "unsupported", "refuted", "contradict", "not_supported")):
        return "Not supported"
    if s.startswith("support"):
        return "Supported"
    return "Cannot be assessed"


def _norm_repro(v) -> str:
    s = str(v or "").strip().lower()
    if s.startswith(("verif", "reproduc", "confirm", "match")):
        return "Verified"
    if s.startswith(("contradict", "fail", "mismatch", "not reproduc", "differ")):
        return "Contradicted"
    return "Impossible to assess"


def _pick(v, options, default):
    s = str(v or "").strip().lower()
    return next((o for o in options if o.lower() == s), next((o for o in options if s.startswith(o.lower()[:5])), default))


def _cap_words(text: str, n: int = 150) -> tuple[str, bool]:
    words = str(text or "").split()
    if len(words) <= n:
        return " ".join(words), False
    cut = " ".join(words[:n])
    end = max(cut.rfind(". "), cut.rfind(".\n"))
    return (cut[: end + 1] if end > len(cut) // 2 else cut + " …"), True


class _Checker:
    def __init__(self, bundle, runs):
        self.bundle, self.runs, self.discarded = bundle, runs, []

    def __call__(self, cits) -> list[dict]:
        out = []
        for c in cits if isinstance(cits, list) else []:
            if not isinstance(c, dict):
                continue
            r = check_citation(c, self.bundle, self.runs)
            (out if r["valid"] else self.discarded).append(r)
        return out


def _items(raw, check) -> list[dict]:
    out = []
    for it in raw if isinstance(raw, list) else []:
        if isinstance(it, str):
            it = {"text": it, "citations": []}
        if isinstance(it, dict) and str(it.get("text", "")).strip():
            out.append({"text": str(it["text"]).strip(), "citations": check(it.get("citations", []))})
    return out


def _as_list(v, text_ok: bool = False) -> list:
    """The model's JSON may have the wrong type: never iterate a string character by character."""
    if isinstance(v, list):
        return v
    if isinstance(v, dict) or (text_ok and isinstance(v, str) and v.strip()):
        return [v]
    return []


def _as_dict(v) -> dict:
    return v if isinstance(v, dict) else {}


def normalize_dossier(raw: dict, bundle, runs: dict) -> dict:
    raw = raw if isinstance(raw, dict) else {}
    check = _Checker(bundle, runs)
    guards: list[str] = []

    summary, cut = _cap_words(raw.get("summary", ""))
    if cut:
        guards.append("summary shortened to 150 words")

    claims = []
    for i, c in enumerate(_as_list(raw.get("main_claims")), 1):
        if isinstance(c, str):
            c = {"claim": c}
        if not isinstance(c, dict) or not str(c.get("claim", "")).strip():
            continue
        cid = _cid(c.get("id") or f"C{i}")
        claims.append({"id": cid, "claim": str(c["claim"]).strip(), "citations": check(c.get("citations", []))})

    evidence, seen = [], set()
    for e in _as_list(raw.get("evidence_check")):
        if not isinstance(e, dict):
            continue
        ent = {"claim_id": _cid(e.get("claim_id", "")), "verdict": _norm_verdict(e.get("verdict")),
               "reproduction": _norm_repro(e.get("reproduction")), "reported": str(e.get("reported", "") or ""),
               "reproduced": str(e.get("reproduced", "") or ""), "explanation": str(e.get("explanation", "") or ""),
               "citations": check(e.get("citations", [])), "guards": []}
        if ent["verdict"] != "Cannot be assessed" and not ent["citations"]:
            ent["guards"].append(f"verdict '{ent['verdict']}' downgraded: no citation could be verified")
            ent["verdict"] = "Cannot be assessed"
        if ent["reproduction"] != "Impossible to assess":
            backing = [c for c in ent["citations"]
                       if (RUN_ID.fullmatch(c["source"]) and runs.get(c["source"]) is not None
                           and runs[c["source"]].returncode == 0)
                       or c["source"].startswith(("data/", "supplement"))]
            if not backing:
                ent["guards"].append(f"reproduction '{ent['reproduction']}' changed: no successful analysis run "
                                     "or data file cited")
                ent["reproduction"] = "Impossible to assess"
        guards += [f"{ent['claim_id']}: {g}" for g in ent["guards"]]
        seen.add(ent["claim_id"])
        evidence.append(ent)
    for c in claims:
        if c["id"] not in seen:
            evidence.append({"claim_id": c["id"], "verdict": "Cannot be assessed", "reproduction": "Impossible to assess",
                             "reported": "", "reproduced": "", "explanation": "The review did not assess this claim.",
                             "citations": [], "guards": ["no evidence-check entry from the model"]})
            guards.append(f"{c['id']}: no evidence-check entry from the model")

    dcc = _as_dict(raw.get("data_code_check"))
    gaps = _as_dict(raw.get("reporting_gaps"))
    rec = _as_dict(raw.get("recommendation"))
    d = {
        "paper_id": bundle.paper_id,
        "folder": bundle.folder.name,
        "title": str(raw.get("title") or bundle.title),
        "summary": summary,
        "main_claims": claims,
        "evidence_check": evidence,
        "data_code_check": {k: _items(dcc.get(k), check) for k in ("verified", "failed", "could_not_run")},
        "reporting_gaps": {k: _items(gaps.get(k), check) for k in ("documented_problems", "missing_information")},
        "questions_for_authors": [str(q).strip() for q in _as_list(raw.get("questions_for_authors"), text_ok=True)
                                  if str(q).strip()],
        "recommendation": {"decision": _pick(rec.get("decision"), DECISIONS, "Major revision"),
                           "confidence": _pick(rec.get("confidence"), CONFIDENCE, "Low"),
                           "justification": str(rec.get("justification", "") or "")},
        "guards": guards,
        "discarded_citations": check.discarded,
    }
    d["citation_stats"] = citation_stats({k: d[k] for k in ("main_claims", "evidence_check", "data_code_check",
                                                            "reporting_gaps")})
    d["citation_stats"]["discarded"] = len(check.discarded)
    d["statistics_check"] = check_bundle(bundle)  # deterministic: reported p-values vs their test statistics
    return d


def failed_dossier(bundle, reason: str) -> dict:
    """Used when the model declines or crashes: the paper is still listed, honestly marked as not assessed."""
    d = normalize_dossier({"summary": "", "recommendation": {"decision": "Major revision", "confidence": "Low",
                                                             "justification": f"Automatic review failed: {reason}"}},
                          bundle, {})
    d["error"] = reason
    return d


# ------------------------------------------------------------------------------------------- Markdown
ICON = {"Supported": "✅", "Partially supported": "🟡", "Not supported": "❌", "Cannot be assessed": "⚪",
        "Verified": "✅", "Contradicted": "❌", "Impossible to assess": "⚪"}


def _cite(pid: str, c: dict) -> str:
    q = c.get("quote", "")
    q = (q[:140] + "…") if len(q) > 140 else q
    mark = " ✓" if c.get("quote_verified") else ""
    note = f" ({c['note']})" if c.get("note") else ""
    return f"[{pid} · {c.get('location') or c.get('source')}" + (f' · "{q}"' if q else "") + f"]{mark}{note}"


def _cites(pid, cits) -> str:
    return "; ".join(_cite(pid, c) for c in cits) if cits else "_no verifiable citation_"


def _md_escape(s: str) -> str:
    return re.sub(r"\|", "/", str(s)).replace("\n", " ")


def render_markdown(d: dict, runs: dict, meta: dict | None = None) -> str:
    pid, meta = d["paper_id"], meta or {}
    rec = d["recommendation"]
    ev = d["evidence_check"]
    count = lambda key, val: sum(e[key] == val for e in ev)
    st = d["citation_stats"]
    L = [f"# Review dossier — {pid}", f"**{d['title']}**", ""]
    if d.get("error"):
        L += [f"> ⚠️ Automatic review failed: {d['error']}", ""]
    L += [f"**Recommendation:** {rec['decision']} (confidence: {rec['confidence']})  ",
          f"**Reproduction:** {count('reproduction', 'Verified')} verified · "
          f"{count('reproduction', 'Contradicted')} contradicted · "
          f"{count('reproduction', 'Impossible to assess')} impossible to assess  ",
          f"**Citations:** {st['valid']} checked against the files ({st['quote_verified']} with the exact quote found), "
          f"{st['discarded']} discarded", "",
          f"## 1. Summary ({len(d['summary'].split())} words)", d["summary"] or "_not available_", "",
          "## 2. Main claims"]
    for c in d["main_claims"]:
        L.append(f"{c['id']}. {c['claim']}  \n   ↳ stated at: {_cites(pid, c['citations'])}")
    L += ["", "## 3. Evidence check", "",
          "| Claim | Verdict | Reproduction | Reported | Reproduced |", "|---|---|---|---|---|"]
    for e in ev:
        L.append(f"| {e['claim_id']} | {ICON[e['verdict']]} {e['verdict']} | {ICON[e['reproduction']]} "
                 f"{e['reproduction']} | {_md_escape(e['reported'])[:120]} | {_md_escape(e['reproduced'])[:120]} |")
    L.append("")
    for e in ev:
        L += [f"**{e['claim_id']} — {e['verdict']} / {e['reproduction']}.** {e['explanation']}",
              f"Evidence: {_cites(pid, e['citations'])}"]
        if e.get("guards"):
            L.append(f"_Automatic check: {'; '.join(e['guards'])}._")
        L.append("")
    L.append("## 4. Data and code check")
    for key, label in (("verified", "Verified"), ("failed", "Failed / does not match"),
                       ("could_not_run", "Could not be run or checked")):
        L.append(f"### {label}")
        items = d["data_code_check"][key]
        L += [f"- {it['text']} — {_cites(pid, it['citations'])}" for it in items] or ["- _none_"]
    L += ["", "## 5. Reporting gaps"]
    for key, label in (("documented_problems", "Documented problems"), ("missing_information", "Missing information")):
        L.append(f"### {label}")
        items = d["reporting_gaps"][key]
        L += [f"- {it['text']} — {_cites(pid, it['citations'])}" for it in items] or ["- _none_"]
    L += ["", "## 6. Questions for the authors"]
    L += [f"{i}. {q}" for i, q in enumerate(d["questions_for_authors"], 1)] or ["_none_"]
    L += ["", "## 7. Recommendation", f"**{rec['decision']}** — confidence **{rec['confidence']}**.", ""]
    if rec.get("criterion"):
        L += [f"Rubric criterion (the first that holds): _{rec['criterion']}_  ",
              f"Central claims: {', '.join(rec.get('central_claims') or []) or '_none named_'}", ""]
    L += [rec["justification"], ""]
    agent_rec = d.get("agent_recommendation")
    if agent_rec:
        L += [f"_Investigating agent's own recommendation: {agent_rec.get('decision')} (confidence "
              f"{agent_rec.get('confidence')}). {agent_rec.get('justification') or ''}_", ""]

    L += ["---", "## Appendix A — Analysis runs (the agent's own code and output)"]
    if not runs:
        L.append("_No analysis was run._")
    for rid, r in runs.items():
        out = (r.stdout or "").strip()
        out = out if len(out) < 2500 else out[:2500] + "\n... (truncated; full output in runs/)"
        L += [f"### {rid} — {r.purpose or 'analysis'} (exit {r.returncode}, {r.seconds}s)",
              *_fence(r.code.strip()[:4000], "python"), "Output:", *_fence(out or "(no output)")]
        if r.returncode != 0 and r.stderr.strip():
            L += ["Error:", *_fence(r.stderr.strip()[-1500:])]
    stat = d.get("statistics_check") or []
    if d["guards"] or d["discarded_citations"] or stat:
        L += ["", "## Appendix B — Automatic checks"]
        L += [f"- {g}" for g in d["guards"]]
        for c in d["discarded_citations"]:
            L.append(f"- discarded citation `{c.get('source')} {c.get('locator')}`: {c.get('note')}")
        if stat:
            bad = [s for s in stat if not s["consistent"]]
            L.append(f"- statistics check (p-value recomputed from each reported test statistic): {len(stat)} "
                     f"found, {len(stat) - len(bad)} consistent, {len(bad)} inconsistent")
            for s in bad:
                L.append(f"  - {s['source']} p.{s['page']}: \"{_md_escape(s['quote'])}\" — recomputed p = "
                         f"{s['computed_p']:.4g}" + ("; changes the significance decision" if s["decision_error"]
                                                     else "") + (f"; {s['note']}" if s.get("note") else ""))
    if meta:
        L += ["", "## Appendix C — Run details", *_fence(json.dumps(meta, indent=1, ensure_ascii=False), "json")]
    return "\n".join(L) + "\n"
