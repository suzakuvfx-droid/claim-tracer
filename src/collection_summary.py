"""Collection-level summary: conflicting findings, shared data, further evidence needed.

Overlaps between papers are first detected deterministically (identical files, shared dataset/cohort
identifiers), then the model writes the summary from the finished dossiers plus those overlaps.
"""
from __future__ import annotations

import re
from collections import Counter, defaultdict

from .prompts import COLLECTION_SCHEMA, COLLECTION_SYSTEM, collection_message

ACCESSION_RES = {
    "GEO": re.compile(r"\bGSE\d{3,}\b"),
    "dbGaP": re.compile(r"\bphs\d{6}(?:\.v\d+)?\b"),
    "Synapse": re.compile(r"\bsyn\d{5,}\b"),
    "EGA": re.compile(r"\bEGA[SD]\d{8,}\b"),
    "ArrayExpress": re.compile(r"\bE-[A-Z]{4}-\d+\b"),
    "SRA/BioProject": re.compile(r"\b(?:PRJ[NED][A-Z]?\d+|[SED]RP\d{5,})\b"),
    # general data repositories (any field); DOIs are compared in lower case
    "Zenodo": re.compile(r"\b10\.5281/zenodo\.\d+\b", re.IGNORECASE),
    "Dryad": re.compile(r"\b10\.5061/dryad\.[a-z0-9]+\b", re.IGNORECASE),
    "figshare": re.compile(r"\b10\.6084/m9\.figshare\.\d+\b", re.IGNORECASE),
    "Dataverse": re.compile(r"\b10\.7910/DVN/[A-Z0-9]+\b", re.IGNORECASE),
    "ICPSR": re.compile(r"\bICPSR\s?\d{4,}\b"),
    "PANGAEA": re.compile(r"\b10\.1594/PANGAEA\.\d+\b", re.IGNORECASE),
    "Mendeley Data": re.compile(r"\b10\.17632/[a-z0-9]+\b", re.IGNORECASE),
    "OSF": re.compile(r"\bosf\.io/[a-z0-9]{5}\b", re.IGNORECASE),
    "PDB": re.compile(r"\bPDB(?:\s+(?:ID|entry|code))?:?\s+([0-9][A-Za-z0-9]{3})\b"),
}
# well-known shared datasets and cohorts, matched case-sensitively as whole words (no "COCO" in "cocoa",
# no "COSMIC" in "cosmic rays")
COHORTS = ["Framingham", "ROSMAP", "Religious Orders Study", "Rush Memory and Aging Project", "TCGA",
           "The Cancer Genome Atlas", "UK Biobank", "ADNI", "COSMIC", "HapMap", "1000 Genomes", "GTEx",
           "Malmö", "Botnia", "NHANES", "Women's Health Initiative", "Nurses' Health Study", "Duke",
           "gnomAD", "ENCODE", "Human Cell Atlas",
           # social sciences and economics
           "PSID", "NLSY79", "NLSY97", "General Social Survey", "European Social Survey", "World Values Survey",
           "Add Health", "IPUMS", "Current Population Survey", "American Community Survey", "Penn World Table",
           "World Development Indicators", "Compustat", "CRSP",
           # machine learning
           "ImageNet", "CIFAR-10", "CIFAR-100", "MNIST", "MS COCO", "SQuAD", "GLUE", "Common Crawl",
           # earth, climate, astronomy, chemistry
           "ERA5", "CMIP5", "CMIP6", "HadCRUT", "MODIS", "Landsat", "Sentinel-2", "SDSS", "Gaia DR2", "Gaia DR3",
           "ChEMBL", "PubChem", "Cambridge Structural Database", "Materials Project"]
_COHORT_RES = {c: re.compile(r"(?<![\w-])" + re.escape(c) + r"(?![\w-])") for c in COHORTS}


def detect_overlaps(bundles) -> list[dict]:
    overlaps = []
    by_hash = defaultdict(set)
    for b in bundles:
        for f in b.files:
            if f.sha1 and f.kind in {"data", "supplement"} and f.size > 0:
                by_hash[f.sha1].add(f"{b.paper_id}:{f.rel}")
    for where in by_hash.values():
        papers = {w.split(":")[0] for w in where}
        if len(papers) > 1:
            overlaps.append({"type": "identical file", "papers": sorted(papers), "detail": sorted(where)})

    mentions = defaultdict(set)
    for b in bundles:
        text = b.readme + "\n" + "\n".join(c.text for c in b.chunks)
        for name, rx in ACCESSION_RES.items():
            for acc in set(rx.findall(text)):
                mentions[f"{name} {acc.lower() if rx.flags & re.IGNORECASE else acc}"].add(b.paper_id)
        for cohort, rx in _COHORT_RES.items():
            if rx.search(text):
                mentions[cohort].add(b.paper_id)
    for key, papers in sorted(mentions.items()):
        if len(papers) > 1:
            overlaps.append({"type": "shared dataset/cohort name", "papers": sorted(papers), "detail": key})
    return overlaps


def summarize_collection(dossiers, bundles, agent, usage, cfg, root_docs: str = "") -> dict:
    overlaps = detect_overlaps(bundles)
    data = None
    if hasattr(agent, "complete_json"):
        try:
            data = agent.complete_json(COLLECTION_SYSTEM, collection_message(dossiers, overlaps, root_docs,
                                                                              cfg.dossier_language),
                                       COLLECTION_SCHEMA, usage)
        except Exception as e:  # the deterministic part is still written  # noqa: BLE001
            print(f"[collection] summary by the model failed ({e}); writing the deterministic part only")
    data = data if isinstance(data, dict) else {}
    out = {"overview": str(data.get("overview", "") or ""), "overlaps_detected": overlaps}
    for key in ("conflicting_findings", "shared_data", "further_evidence_needed"):
        items = []
        for it in data.get(key) or []:
            if isinstance(it, str):
                it = {"description": it, "papers": []}
            if isinstance(it, dict) and it.get("description"):
                items.append({"description": str(it["description"]), "papers": [str(p) for p in it.get("papers", [])]})
        out[key] = items
    if not out["shared_data"]:
        out["shared_data"] = [{"description": f"{o['type']}: {o['detail']}", "papers": o["papers"]} for o in overlaps]
    return out


def render_collection_md(summary: dict, dossiers: list[dict], run_details: dict) -> str:
    L = ["# Collection summary", ""]
    L += ["| Paper | Recommendation | Verified | Contradicted | Impossible to assess | Citations checked |",
          "|---|---|---|---|---|---|"]
    for d in dossiers:
        n = Counter(e["reproduction"] for e in d["evidence_check"])
        r = d["recommendation"]
        L.append(f"| {d['paper_id']} | {r['decision']} ({r['confidence']}) | {n['Verified']} | {n['Contradicted']} | "
                 f"{n['Impossible to assess']} | {d['citation_stats']['valid']}/{d['citation_stats']['valid'] + d['citation_stats']['discarded']} |")
    L += ["", "## Overview", summary.get("overview") or "_not available_", ""]
    for key, label in (("conflicting_findings", "Conflicting findings across papers"),
                       ("shared_data", "Studies that share data"),
                       ("further_evidence_needed", "Further evidence needed")):
        L.append(f"## {label}")
        items = summary.get(key) or []
        L += [f"- {it['description']}" + (f" _(papers: {', '.join(it['papers'])})_" if it["papers"] else "")
              for it in items] or ["- _none found_"]
        L.append("")
    if summary.get("overlaps_detected"):
        L.append("### Automatically detected overlaps")
        L += [f"- {o['type']}: {o['detail']} ({', '.join(o['papers'])})" for o in summary["overlaps_detected"]]
        L.append("")
    t = run_details.get("total", {})
    L += ["## Run details",
          f"- Reviewer: {run_details.get('reviewer')}",
          (f"- Papers: {run_details.get('papers')} · time: {t.get('seconds')} s · API calls: {t.get('api_calls')} · "
           f"cost: ${t.get('cost_usd')}"),
          (f"- Tokens: input {t.get('input_tokens')}, output {t.get('output_tokens')}, "
           f"cache write {t.get('cache_write_tokens')}, cache read {t.get('cache_read_tokens')}")]
    return "\n".join(L) + "\n"
