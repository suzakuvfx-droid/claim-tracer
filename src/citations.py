"""Deterministic citation checker: every citation in a dossier must point at something that exists.

A citation is {"source": "paper.pdf" | "data/x.csv" | "R3", "locator": "p.5" | "L10-L12" | "Sheet1!L4", "quote": "..."}.
For each one we check that the file/page/lines/run exist and that the quote really appears there
(after normalising spacing, hyphenation, ligatures and punctuation). If the quote sits on a different
page or line than the model said, the locator is corrected and the fix is recorded in `note`.
"""
from __future__ import annotations

import re
import unicodedata

from .agent_tools import file_lines, sheet_lines
from .collection import SHEET_EXTS, PaperBundle, is_text_file, normalize_rel

PAGE_RE = re.compile(r"\bp(?:age|g|p)?\.?\s*(\d+)", re.IGNORECASE)
LINES_RE = re.compile(r"\bL(\d+)(?:\s*[-–—]\s*L?(\d+))?")
SHEET_RE = re.compile(r"^\s*([^!]+)!")
RUN_RE = re.compile(r"^(?:analysis\s+)?(?:run[\s:#-]*)?R(\d+)$", re.IGNORECASE)


NUM_TOKEN = re.compile(r"[a-z0-9]+(?:\.[0-9]+)?")


def norm_spaced(text: str) -> str:
    """NFKC + lower-case; a dot survives only between two digits (decimal point)."""
    text = unicodedata.normalize("NFKC", text or "").lower()
    text = text.replace("−", "-").replace("–", "-").replace("—", "-").replace("·", ".")
    return re.sub(r"(?<!\d)\.|\.(?!\d)", " ", text)


def norm(text: str) -> str:
    """Drop spacing/punctuation/hyphenation but keep decimal points, so '1.25' never matches '12.5'."""
    return re.sub(r"[^a-z0-9.]", "", norm_spaced(text))


def quote_in(quote: str, text: str) -> bool:
    q = norm(quote)
    if len(q) < 3:
        return False
    nt = norm(text)
    if q in nt:
        return True
    parts = [norm(p) for p in re.split(r"\.\.\.|…|\[\.\.\.\]", quote)]
    parts = [p for p in parts if len(p) >= 8]
    if len(parts) > 1 and all(p in nt for p in parts):
        return True
    qt = NUM_TOKEN.findall(norm_spaced(quote))
    if len(qt) >= 6:  # long quote, small extraction differences: every number must still match exactly
        tt = set(NUM_TOKEN.findall(norm_spaced(text)))
        if not all(t in tt for t in qt if any(ch.isdigit() for ch in t)):
            return False
        return sum(t in tt for t in qt) / len(qt) >= 0.9
    return False


def _run_text(run) -> str:
    return f"{run.stdout}\n{run.code}"


def _run_order(rid: str) -> int:
    return int(rid[1:]) if rid[1:].isdigit() else 10**6


def _has_text(page_text: str, min_chars: int = 100) -> bool:
    return len(re.sub(r"\s", "", page_text or "")) >= min_chars


def scanned_pdf(pages: list[str]) -> bool:
    """A scanned PDF (image pages, no text layer): most of its pages have no text. In a born-digital paper only a
    few pages (full-page figures) lack text, and quotes on those pages are still checked."""
    return bool(pages) and sum(not _has_text(p) for p in pages) >= len(pages) / 2


def _section_for(bundle: PaperBundle, rel: str, page: int, quote: str) -> str:
    on_page = [c for c in bundle.chunks if c.doc_id == rel and c.page == page]
    for c in on_page:
        if quote and quote_in(quote, c.text):
            return c.section if c.section != "body" else ""
    return ""


def check_citation(cit: dict, bundle: PaperBundle, runs: dict) -> dict:
    source = normalize_rel(str(cit.get("source", "")))
    locator = str(cit.get("locator", "") or "")
    quote = str(cit.get("quote", "") or "").strip().strip('"“”')
    out = {"source": source, "locator": locator, "quote": quote, "valid": False, "quote_verified": False,
           "location": "", "note": ""}

    for prefix in sorted({bundle.folder.name, bundle.paper_id}, key=len, reverse=True):  # "01_Meigs_2008/paper.pdf"
        if source.startswith(prefix) and source[len(prefix):len(prefix) + 1] in {"/", ":", "·", " "}:
            source = source[len(prefix):].lstrip("/:· ")
            break
    out["source"] = source

    m = RUN_RE.match(source.replace(" ", "")) or RUN_RE.match(source)
    if m:
        rid = f"R{m.group(1)}"
        run = runs.get(rid)
        found = run is not None and bool(quote) and quote_in(quote, _run_text(run))
        if run is not None and (found or not quote):
            out.update(source=rid, location=f"analysis run {rid}", quote_verified=found, valid=True)
            if run.returncode != 0:
                out["note"] = f"run {rid} exited with code {run.returncode}"
            return out
        # the quote is not in the cited run: like a wrong page, it is moved to the run that really printed it
        other = next((k for k in sorted(runs, key=_run_order) if k != rid and quote and quote_in(quote, _run_text(runs[k]))),
                     None)
        if other is None:
            out["note"] = (f"analysis run {rid} does not exist" if run is None
                           else f"quote not found in the code or output of run {rid}")
            if run is not None:
                out.update(source=rid, location=f"analysis run {rid}")
            return out
        out.update(source=other, location=f"analysis run {other}", quote_verified=True, valid=True,
                   note=f"run corrected from {rid} to {other}")
        if runs[other].returncode != 0:
            out["note"] += f"; run {other} exited with code {runs[other].returncode}"
        return out

    f = bundle.file(source)
    if f is None and source.lower() in {"paper", "main text", "article", "manuscript"} and bundle.paper_file:
        f = bundle.file(bundle.paper_file.name)
    if f is None:  # allow a bare file name if it is unique in the folder
        cands = [x for x in bundle.files if x.rel.split("/")[-1] == source.split("/")[-1]]
        f = cands[0] if len(cands) == 1 else None
    if f is None:
        out["note"] = f"'{source}' is not a file of this paper"
        return out
    out["source"] = f.rel
    path = bundle.folder / f.rel

    if f.rel in bundle.page_text:  # PDF: page-level check
        pages = bundle.page_text[f.rel]
        pm = PAGE_RE.search(locator)
        page = int(pm.group(1)) if pm else None
        if page is not None and not 1 <= page <= len(pages):
            out["note"] = f"page {page} out of range (1-{len(pages)})"
            page = None
        if quote:
            if page and quote_in(quote, pages[page - 1]):
                out["quote_verified"] = True
            else:
                found = next((i + 1 for i, t in enumerate(pages) if quote_in(quote, t)), None)
                if found:
                    if page:
                        out["note"] = f"page corrected from p.{page} to p.{found}"
                    page, out["quote_verified"] = found, True
            if not out["quote_verified"] and page and scanned_pdf(pages) and not _has_text(pages[page - 1]):
                # scanned paper: the model reads the page image, but there is no text to check the quote against
                out["valid"] = True
                out["location"] = f"{f.rel} p.{page}"
                out["note"] = f"p.{page} has no text layer (scanned page): page checked, quote not checkable"
                return out
            if not out["quote_verified"]:  # an invented or misremembered quote is never evidence
                out["note"] = f"quote not found anywhere in {f.rel}"
                return out
        if page is None and not out["quote_verified"]:
            out["note"] = out["note"] or "no valid page given and quote not found in the file"
            return out
        out["valid"] = True
        sec = _section_for(bundle, f.rel, page, quote) if page else ""
        out["location"] = f"{f.rel} p.{page}" + (f" §{sec}" if sec else "")
        extra = re.sub(PAGE_RE, "", locator).strip(" ,;")
        if extra:  # keep "Table 3" / "Fig. 1B" labels
            out["location"] += f" ({extra})"
        return out

    ext = path.suffix.lower()
    if ext in SHEET_EXTS or is_text_file(path):
        sm = SHEET_RE.match(locator)
        want = sm.group(1).strip().strip("'\"") if sm else None
        try:
            lines, sheet = file_lines(path, want)
            if ext in SHEET_EXTS and want and want != sheet:  # unknown sheet name: find the quote's sheet
                sheets = sheet_lines(path)
                sheet = next((s for s, ls in sheets.items() if quote and quote_in(quote, "\n".join(ls))), None)
                if sheet is None:
                    out["note"] = f"sheet '{want}' not found in {f.rel}"
                    return out
                out["note"] = f"sheet corrected from '{want}' to '{sheet}'"
                lines = sheets[sheet]
        except Exception as e:  # any reader error (xlsx, xls, docx, pdf) becomes a note on the citation  # noqa: BLE001
            out["note"] = f"could not read file: {e}"
            return out
        lm = LINES_RE.search(locator)
        a = b = None
        if lm:
            a = int(lm.group(1))
            b = int(lm.group(2) or a)
            a, b = min(a, b), max(a, b)
            if not (1 <= a <= len(lines)):
                out["note"] = f"line {a} out of range (1-{len(lines)})"
                a = b = None
            else:
                b = min(b, len(lines), a + 500)
        if quote:
            if a and quote_in(quote, "\n".join(lines[a - 1:b])):
                out["quote_verified"] = True
            else:
                hit = next((i + 1 for i, l in enumerate(lines[:200_000]) if quote_in(quote, l)), None)
                if hit:
                    if a:
                        out["note"] = f"lines corrected from L{a} to L{hit}"
                    a = b = hit
                    out["quote_verified"] = True
            if not out["quote_verified"]:
                out["note"] = f"quote not found in {f.rel}" + (f" sheet '{sheet}'" if ext in SHEET_EXTS else "")
                return out
        out["valid"] = True
        where = f"{sheet}!" if sheet and ext in SHEET_EXTS else ""
        out["location"] = f.rel + (f" {where}L{a}" + (f"-L{b}" if b and b != a else "") if a else "")
        return out

    out.update(valid=True, location=f.rel, note="binary file: existence checked, quote not checkable")
    return out


def citation_stats(dossier: dict) -> dict:
    cits = list(iter_citations(dossier))
    n = len(cits)
    valid = sum(c.get("valid", False) for c in cits)
    quoted = sum(c.get("quote_verified", False) for c in cits)
    return {"citations": n, "valid": valid, "quote_verified": quoted,
            "invalid": n - valid, "valid_pct": round(100 * valid / n, 1) if n else 0.0}


def iter_citations(obj):
    if isinstance(obj, dict):
        if "citations" in obj and isinstance(obj["citations"], list):
            yield from (c for c in obj["citations"] if isinstance(c, dict))
        for k, v in obj.items():
            if k != "citations":
                yield from iter_citations(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from iter_citations(v)
