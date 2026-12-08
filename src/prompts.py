"""Prompts and JSON schemas for the reviewing agent. Kept in one place so they can be disclosed in the Writeup."""
from __future__ import annotations

import json

VERDICTS = ["Supported", "Partially supported", "Not supported", "Cannot be assessed"]
REPRO = ["Verified", "Contradicted", "Impossible to assess"]
DECISIONS = ["Accept", "Minor revision", "Major revision", "Reject"]
CONFIDENCE = ["Low", "Medium", "High"]
# Decision rubric: checked in this order, the first criterion that holds decides. The decision is the text before
# ":" (set in code, so it can never disagree with the criterion that was cited).
DECISION_CRITERIA = [
    "Reject: the main conclusion is contradicted by the paper's own data or by the reproduction",
    "Major revision: a central reported number is contradicted beyond rounding",
    "Major revision: the test behind a central result is not identified or does not reproduce the reported statistic",
    ("Major revision: the design or analysis of a central result can bias or inflate it, and the paper does not "
     "rule this out"),
    "Accept: the central claims reproduce and only trivial issues remain",
    ("Minor revision: the central claims hold; problems are limited to non-central claims, wording, labels, "
     "text-table mismatches that change no conclusion, or details that can be added without new analysis"),
]
DECISION_RULES = (
    "Decision rubric (the same for every paper):\n"
    "1. Name the central claims: the 1-3 claims the paper's main conclusion rests on.\n"
    "2. Go through these criteria in order and choose the FIRST one that holds:\n"
    + "\n".join(f"   - {c}" for c in DECISION_CRITERIA) + "\n"
    "3. Missing data or code is not by itself a reason for a worse decision: it lowers the confidence.\n"
    "4. Confidence: High = every central claim was recomputed from the shared data or tables (Verified or "
    "Contradicted); Medium = some central claims were recomputed and the rest only checked for consistency; "
    "Low = no central claim could be recomputed.")

CITATION = {
    "type": "object",
    "properties": {
        "source": {"type": "string", "description": "File path relative to the paper folder (paper.pdf, data/x.csv, "
                                                   "supplements/y.pdf) or an analysis run id such as R3."},
        "locator": {"type": "string", "description": "PDF page 'p.5' (optionally ', Table 2' or ', Fig. 1B'); "
                                                    "text/CSV lines 'L10-L12'; spreadsheet 'Sheet1!L4'; '' for runs."},
        "quote": {"type": "string", "description": "Short exact excerpt (max 25 words) copied verbatim from that "
                                                  "location or from the run output."},
    },
    "required": ["source", "locator", "quote"],
    "additionalProperties": False,
}
# shared parts are defined once ($defs) and referenced: the citation object used to be copied 8 times
CITES = {"$ref": "#/$defs/citations"}
ITEMS = {"$ref": "#/$defs/items"}
DEFS = {
    "citation": CITATION,
    "citations": {"type": "array", "items": {"$ref": "#/$defs/citation"}},
    "item": {"type": "object", "properties": {"text": {"type": "string"}, "citations": CITES},
             "required": ["text", "citations"], "additionalProperties": False},
    "items": {"type": "array", "items": {"$ref": "#/$defs/item"}},
}

DOSSIER_SCHEMA = {
    "$defs": DEFS,
    "type": "object",
    "properties": {
        "title": {"type": "string"},
        "summary": {"type": "string", "description": "What the paper claims, at most 120 words."},
        "main_claims": {"type": "array", "items": {
            "type": "object",
            "properties": {"id": {"type": "string", "description": "C1, C2, ..."},
                           "claim": {"type": "string"}, "citations": CITES},
            "required": ["id", "claim", "citations"], "additionalProperties": False}},
        "evidence_check": {"type": "array", "items": {
            "type": "object",
            "properties": {
                "claim_id": {"type": "string"},
                "verdict": {"type": "string", "enum": VERDICTS},
                "reproduction": {"type": "string", "enum": REPRO},
                "reported": {"type": "string", "description": "What the authors report (numbers), or ''."},
                "reproduced": {"type": "string", "description": "What your own analysis obtained, or ''."},
                "explanation": {"type": "string"},
                "citations": CITES},
            "required": ["claim_id", "verdict", "reproduction", "reported", "reproduced", "explanation", "citations"],
            "additionalProperties": False}},
        "data_code_check": {"type": "object", "properties": {
            "verified": ITEMS, "failed": ITEMS, "could_not_run": ITEMS},
            "required": ["verified", "failed", "could_not_run"], "additionalProperties": False},
        "reporting_gaps": {"type": "object", "properties": {
            "documented_problems": ITEMS, "missing_information": ITEMS},
            "required": ["documented_problems", "missing_information"], "additionalProperties": False},
        "questions_for_authors": {"type": "array", "items": {"type": "string"}},
        "recommendation": {"type": "object", "properties": {
            "decision": {"type": "string", "enum": DECISIONS},
            "confidence": {"type": "string", "enum": CONFIDENCE},
            "justification": {"type": "string"}},
            "required": ["decision", "confidence", "justification"], "additionalProperties": False},
    },
    "required": ["title", "summary", "main_claims", "evidence_check", "data_code_check", "reporting_gaps",
                 "questions_for_authors", "recommendation"],
    "additionalProperties": False,
}


def system_prompt(max_turns: int) -> str:
    return f"""You are a meticulous scientific reviewer and reproducibility analyst. You review ONE paper using ONLY the files in its folder (paper.pdf, README.md, data/, supplements/). There is no internet. Do not use outside knowledge as evidence about this paper; general statistical and methodological knowledge is fine for judging methods.

Your goal is not to summarise the paper but to reproduce it: take the paper, its data and its methods, redo the analysis step by step with Python, and compare what you get with what the authors reported. The paper can come from any scientific field (life sciences, medicine, physics, chemistry, earth sciences, economics, psychology, social sciences, computer science, ...): use the methods and standards of that field.

How to work:
1. Read the attached paper and the README, then call list_files.
2. Pick the paper's 4-8 main claims, favouring the quantitative claims its conclusions rest on. Note where each is stated (page + exact quote).
3. For each claim, find the evidence in the paper (results text, tables, figure captions, supplements) and the data files that bear on it.
4. Reproduce with run_python: load the files and recompute the reported numbers (counts, means and SDs, rates, effect sizes, regression coefficients and standard errors, test statistics and p-values, odds/hazard ratios, model or classifier metrics, fitted parameters, physical or chemical quantities, ...). Write small focused scripts, print every number you compare, and fix your code when it fails. If the authors shared code in R, MATLAB, Stata, Julia or another language, read it to learn exactly what they computed and re-implement that in Python (other programs cannot run here). If a claim is a derivation or a model rather than a data analysis, check it numerically (sympy, numpy, scipy) or by internal consistency.
5. Compare with what the authors reported. Call it a match only within the reported rounding (or a tolerance you state). Report both numbers.
6. Check consistency between abstract, text, tables, figures and data (totals that do not add up, numbers that differ between places, denominators, units, percentages that do not match their counts). Without raw data you can still check internal consistency: p-values against their test statistics, confidence intervals against estimates, and whether a mean of integer-valued data (e.g. Likert items) is possible for its N (GRIM test).
7. If the data needed is not in the folder (for example individual-level data was not shared), the reproduction is "Impossible to assess"; say exactly what is missing. Never invent numbers, files or evidence.

Evidence rules:
- Every statement in the review must be backed by citations {{source, locator, quote}}: source is a file path relative to the folder or a run id (R1, R2, ...); locator is the PDF page "p.N" (N = page index in the PDF file, 1 = first page, NOT the journal's printed page number), lines "L10-L12" as numbered by read_file, or "Sheet!L4" for spreadsheets; quote is a short verbatim excerpt from that exact place or from the run output. Quotes are checked automatically against the text that read_file, search and run_python return (not against the PDF image), and a citation whose quote is not found there is discarded: copy quotes from tool output, keep them short (a number with its label is enough, e.g. "C statistic 0.900"), and never paraphrase inside a quote. Text drawn inside a figure (axis labels, numbers on bars or panels) is not in that text: for a value read from inside a figure, quote the figure caption or the sentence that reports the value, and say in the explanation that the value was read from the figure.
- Citations are verified automatically against the files. Citations that cannot be found are discarded, and verdicts left without valid evidence are downgraded to "Cannot be assessed".
- Verdict scale: Supported / Partially supported / Not supported / Cannot be assessed. Reproduction status: Verified / Contradicted / Impossible to assess.
- Reporting gaps: keep documented problems (errors, inconsistencies, questionable methods you can point to) separate from missing information (things a reader needs that are not reported).

Budget: about {max_turns} tool calls in total. Prefer one well-written script over many tiny ones. When you have finished investigating, reply with a short plain-text note that starts with DONE and lists, per claim, what you verified."""


def task_message(bundle, file_listing: str, paper_text: str | None) -> str:
    parts = [f"Paper ID: {bundle.paper_id}", f"Folder: {bundle.folder.name}", "",
             "README.md of this folder:", bundle.readme.strip() or "(no README)", "",
             "Files:", file_listing]
    if paper_text is None:  # None = the PDF itself goes with this message
        parts += ["", f"The paper is attached as a PDF ({bundle.n_pages} pages)."]
    elif paper_text:
        parts += ["", "Paper text (the PDF is not attached; page markers give the PDF page numbers):", paper_text]
    else:
        parts += ["", ("The paper text could not be extracted (the paper file is damaged, encrypted or a scan without "
                       "a text layer). Work from the README, the data and the supplements, and say in the dossier "
                       "that the paper itself could not be read.")]
    # local imports keep prompts.py free of module-level package imports
    from .citations import scanned_pdf
    from .statcheck import check_bundle, summary_for_prompt

    stat_note = summary_for_prompt(check_bundle(bundle))
    if stat_note:
        parts += ["", stat_note]

    pages = bundle.page_text.get(bundle.paper_file.name, []) if bundle.paper_file else []
    if scanned_pdf(pages):
        parts += ["", ("Note: this PDF is a scan with little or no text layer. read_file and search cannot see "
                       "the text of its image pages: read them in the attached PDF and cite them as p.N with a "
                       "short quote (quotes on scanned pages are accepted without the automatic check).")]
    parts += ["", "Review this paper as instructed. Start now."]
    return "\n".join(parts)


def final_instruction(language: str, schema_in_text: bool = False) -> str:
    """schema_in_text: the request has no output_config.format, so the schema goes in the message itself."""
    fmt = ("Reply with ONE JSON object only (no Markdown fences, no text before or after it) that follows this "
           f"JSON schema:\n{json.dumps(DOSSIER_SCHEMA, separators=(',', ':'))}\n\n" if schema_in_text else "")
    return (f"{fmt}Now write the final review dossier as JSON that matches the schema. Write all prose in {language}. "
            "Summary: at most 120 words. Number the main claims C1, C2, ... and give exactly one evidence_check "
            "entry per claim. Cite your analysis runs (R1, R2, ...) for every reproduced number and the paper/data "
            "location for every reported number. Use only evidence you actually saw; if a claim could not be checked, "
            "say so and use 'Cannot be assessed' / 'Impossible to assess'. Put failed or impossible reproductions in "
            "data_code_check.failed or could_not_run with the reason. Questions for authors: 3-6 specific questions. "
            "Recommendation: apply the decision rubric below, name the criterion you used and the central claims "
            f"in the justification (2-4 sentences).\n\n{DECISION_RULES}")


# ----------------------------------------------------------------------------- rubric decision
DECISION_SCHEMA = {
    "type": "object",
    "properties": {
        "central_claims": {"type": "array", "items": {"type": "string"},
                           "description": "Ids of the 1-3 claims the main conclusion rests on (C1, C3, ...)."},
        "criterion": {"type": "string", "enum": DECISION_CRITERIA},
        "confidence": {"type": "string", "enum": CONFIDENCE},
        "justification": {"type": "string", "description": "2-4 sentences: which claims and which evidence in the "
                                                           "dossier make this criterion the first one that holds."},
    },
    "required": ["central_claims", "criterion", "confidence", "justification"],
    "additionalProperties": False,
}

DECISION_SYSTEM = ("You are the handling editor of a journal. You receive a finished reproducibility review "
                   "(a dossier) of one paper. Do not review the paper again and do not add facts: decide only from "
                   "the evidence in the dossier, by applying this rubric exactly as written.\n\n" + DECISION_RULES)


def decision_message(d: dict, language: str) -> str:
    """The dossier without its citations (already checked), the run log, and the investigating agent's own
    recommendation (left out so it cannot anchor the decision: the rubric is applied to the evidence alone)."""
    compact = {
        "main_claims": [{"id": c["id"], "claim": c["claim"]} for c in d.get("main_claims", [])],
        "evidence_check": [{k: e.get(k) for k in ("claim_id", "verdict", "reproduction", "reported", "reproduced",
                                                  "explanation")} for e in d.get("evidence_check", [])],
        "data_code_check": {k: [it["text"] for it in v] for k, v in (d.get("data_code_check") or {}).items()},
        "reporting_gaps": {k: [it["text"] for it in v] for k, v in (d.get("reporting_gaps") or {}).items()},
    }
    return (f"Paper {d.get('paper_id')}: {d.get('title')}\n\nSummary: {d.get('summary')}\n\n"
            f"Dossier:\n{json.dumps(compact, ensure_ascii=False, indent=1)}\n\n"
            f"Apply the rubric. Write the justification in {language}.")


# ----------------------------------------------------------------------------- collection summary
COLLECTION_SCHEMA = {
    "type": "object",
    "properties": {
        "overview": {"type": "string", "description": "3-6 sentences on the collection as a whole."},
        "conflicting_findings": {"type": "array", "items": {
            "type": "object", "properties": {"description": {"type": "string"},
                                             "papers": {"type": "array", "items": {"type": "string"}}},
            "required": ["description", "papers"], "additionalProperties": False}},
        "shared_data": {"type": "array", "items": {
            "type": "object", "properties": {"description": {"type": "string"},
                                             "papers": {"type": "array", "items": {"type": "string"}}},
            "required": ["description", "papers"], "additionalProperties": False}},
        "further_evidence_needed": {"type": "array", "items": {
            "type": "object", "properties": {"description": {"type": "string"},
                                             "papers": {"type": "array", "items": {"type": "string"}}},
            "required": ["description", "papers"], "additionalProperties": False}},
    },
    "required": ["overview", "conflicting_findings", "shared_data", "further_evidence_needed"],
    "additionalProperties": False,
}

COLLECTION_SYSTEM = ("You are the editor of a set of independent paper reviews. Using ONLY the dossiers and the "
                     "detected overlaps given to you, summarise the collection: findings that conflict across papers, "
                     "studies that share the same data, cohorts or samples, and what further evidence is needed. "
                     "Refer to papers by their IDs. Do not add facts that are not in the dossiers. If there are no "
                     "real conflicts, say so rather than inventing one.")


def collection_message(dossiers: list[dict], overlaps: list[dict], root_docs: str, language: str) -> str:
    compact = []
    for d in dossiers:
        compact.append({
            "paper_id": d.get("paper_id"), "title": d.get("title"), "summary": d.get("summary"),
            "claims": [{"id": c.get("id"), "claim": c.get("claim")} for c in d.get("main_claims", [])],
            "evidence": [{"claim_id": e.get("claim_id"), "verdict": e.get("verdict"),
                          "reproduction": e.get("reproduction"), "explanation": e.get("explanation", "")[:400]}
                         for e in d.get("evidence_check", [])],
            "missing": [g.get("text") for g in d.get("reporting_gaps", {}).get("missing_information", [])][:6],
            "recommendation": d.get("recommendation"),
        })
    return (f"Write in {language}.\n\nCollection documentation:\n{root_docs or '(none)'}\n\n"
            f"Automatically detected overlaps (identical files, shared dataset names):\n"
            f"{json.dumps(overlaps, ensure_ascii=False, indent=1)}\n\n"
            f"Dossiers:\n{json.dumps(compact, ensure_ascii=False, indent=1)}")


# ----------------------------------------------------------------------------- local (text-protocol) agent
LOCAL_PROTOCOL = """You can use tools by replying with ONE JSON object and nothing else:
{"tool": "list_files", "args": {}}
{"tool": "read_file", "args": {"path": "data/x.csv", "start_line": 1, "num_lines": 40}}
{"tool": "read_file", "args": {"path": "paper.pdf", "page": 3}}
{"tool": "search", "args": {"query": "area under the curve"}}
{"tool": "run_python", "args": {"code": "import pandas as pd\\nprint(pd.read_csv('data/x.csv').describe())", "purpose": "..."}}
{"tool": "done", "args": {"note": "what you verified"}}
After each call you will receive the result. Use "done" when you have enough evidence."""


def local_final_instruction(language: str) -> str:
    skeleton = {
        "title": "", "summary": "",
        "main_claims": [{"id": "C1", "claim": "", "citations": [{"source": "paper.pdf", "locator": "p.1", "quote": ""}]}],
        "evidence_check": [{"claim_id": "C1", "verdict": "|".join(VERDICTS), "reproduction": "|".join(REPRO),
                            "reported": "", "reproduced": "", "explanation": "",
                            "citations": [{"source": "R1", "locator": "", "quote": ""}]}],
        "data_code_check": {"verified": [{"text": "", "citations": []}], "failed": [], "could_not_run": []},
        "reporting_gaps": {"documented_problems": [], "missing_information": []},
        "questions_for_authors": [""],
        "recommendation": {"decision": "|".join(DECISIONS), "confidence": "|".join(CONFIDENCE), "justification": ""},
    }
    return (final_instruction(language) + "\nReturn ONLY one JSON object with exactly this structure "
            "(pick one value where options are separated by |):\n" + json.dumps(skeleton, indent=1))
