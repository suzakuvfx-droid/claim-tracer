"""Turn a paper (PDF, txt/md, or JSON) into a list of numbered evidence chunks."""
from __future__ import annotations

import json
import re
from itertools import pairwise
from pathlib import Path

from .schema import Chunk

SECTION_NAMES = [
    "abstract", "introduction", "background", "related work", "methods", "method",
    "materials and methods", "methodology", "experimental setup", "experiments",
    "results", "results and discussion", "discussion", "conclusion", "conclusions",
    "limitations", "acknowledgments", "acknowledgements", "references", "appendix",
]
_SECTION_RE = re.compile(
    r"^\s*(?:\d+(?:\.\d+)*\.?\s+|[IVX]+\.\s+)?(" + "|".join(re.escape(s) for s in SECTION_NAMES) + r")\s*:?\s*$",
    re.IGNORECASE,
)
_CAPTION_RE = re.compile(r"^\s*(fig(?:ure)?\.?|table)\s*\d+", re.IGNORECASE)
STOP_SECTIONS = {"references", "acknowledgments", "acknowledgements"}


def normalize_section(name: str) -> str:
    n = name.strip().lower()
    n = re.sub(r"^\s*(?:\d+(?:\.\d+)*\.?|[ivx]+\.)\s+", "", n)
    if n in {"method", "materials and methods", "methodology", "experimental setup"}:
        return "methods"
    if n in {"conclusions"}:
        return "conclusion"
    return n


def detect_section(line: str) -> str | None:
    m = _SECTION_RE.match(line)
    return normalize_section(m.group(1)) if m else None


def _clean(text: str) -> str:
    text = text.replace("­", "")
    text = re.sub(r"(\w)-\n(\w)", r"\1\2", text)  # de-hyphenate line breaks
    text = re.sub(r"\s*\n\s*", " ", text)
    return re.sub(r"\s{2,}", " ", text).strip()


def chunks_from_text(text: str, doc_id: str, min_chars: int = 40) -> list[Chunk]:
    """Split plain text into paragraph chunks, tracking the current section heading."""
    chunks: list[Chunk] = []
    section = "body"
    blocks = re.split(r"\n\s*\n", text)
    for block in blocks:
        lines = [l for l in block.strip().splitlines() if l.strip()]
        if not lines:
            continue
        # A heading may sit alone or as the first line of a block.
        sec = detect_section(lines[0])
        if sec:
            section = sec
            lines = lines[1:]
            if not lines:
                continue
        if section in STOP_SECTIONS:
            continue
        body = _clean("\n".join(lines))
        if len(body) < min_chars:
            continue
        kind = "caption" if _CAPTION_RE.match(body) else ("abstract" if section == "abstract" else "paragraph")
        chunks.append(Chunk(chunk_id=f"{doc_id}::p{len(chunks)}", doc_id=doc_id, text=body, section=section, kind=kind))
    return chunks


def _group_paragraphs(lines: list[dict], h: float, max_chars: int = 1200) -> list[str]:
    """Group consecutive text lines ({top, bottom, text}) into paragraphs: vertical gaps, headings, size cap."""
    paras, cur, prev_bottom = [], [], None
    for ln in lines:
        text = ln["text"].strip()
        if not text:
            continue
        gap = (ln["top"] - prev_bottom) if prev_bottom is not None else 0.0
        size = sum(len(x) for x in cur)
        if cur and (gap > 0.7 * h or gap < -2 * h or detect_section(text)
                    or (size > max_chars and cur[-1].rstrip().endswith("."))):
            paras.append("\n".join(cur))
            cur = []
        cur.append(text)
        prev_bottom = ln["bottom"]
    if cur:
        paras.append("\n".join(cur))
    return paras


def _find_gutters(words: list[dict], width: float, h: float) -> list[float]:
    """x positions of column gutters (2 or 3 column layouts): vertical bands that almost no word covers
    and that have a large share of the page's words fully on each side."""
    n, size = len(words), int(width) + 2
    cover = [0] * size
    for w in words:
        for x in range(max(0, int(w["x0"])), min(size - 1, int(w["x1"])) + 1):
            cover[x] += 1
    used = sorted(c for c in cover if c > 0)
    if not used:
        return []
    thr = 0.7 * used[len(used) // 2]  # a valley: wide tables/captions may still cross the gutter
    gutters: list[float] = []
    x, hi = int(width * 0.08), int(width * 0.92)
    while x <= hi:
        if cover[x] > thr:
            x += 1
            continue
        start = x
        while x <= hi and cover[x] <= thr:
            x += 1
        bottom = min(cover[start:x])
        lows = [i for i in range(start, x) if cover[i] == bottom]
        mid = (lows[0] + lows[-1]) / 2  # centre of the deepest part of the valley
        left = sum(1 for w in words if w["x1"] <= mid)
        right = sum(1 for w in words if w["x0"] >= mid)
        balanced = min(left, right) >= 0.12 * n and n - left - right <= 0.12 * n
        if balanced and (not gutters or mid - gutters[-1] > 2 * h):
            gutters.append(mid)
    if not gutters or len(gutters) > 2:
        return []
    # every column must look like running text, not table cells: wide enough, several words per line
    x_min, x_max = min(w["x0"] for w in words), max(w["x1"] for w in words)
    bounds = [x_min, *gutters, x_max]
    for a, b in pairwise(bounds):
        inside = [w for w in words if w["x0"] >= a - 1 and w["x1"] <= b + 1]
        lines = {round(w["top"] / max(h, 1.0)) for w in inside}
        if b - a < 0.2 * (x_max - x_min) or not lines or len(inside) / len(lines) < 3.5:
            return []
    return gutters


def words_to_paragraphs(words: list[dict], width: float, max_chars: int = 1200) -> list[str]:
    """Reading-order paragraphs from pdfplumber words ({text, x0, x1, top, bottom}).

    Finds the real column gutter, splits every text row at it, reads the left column then the right
    column, and keeps rows that cross the gutter (titles, headers, wide captions) whole and in place."""
    words = [w for w in words if str(w.get("text", "")).strip()]
    if not words:
        return []
    heights = sorted(max(1.0, w["bottom"] - w["top"]) for w in words)
    h = heights[len(heights) // 2]
    rows: list[dict] = []  # words sharing a baseline
    for w in sorted(words, key=lambda w: (w["top"], w["x0"])):
        if rows and abs(w["top"] - rows[-1]["top"]) <= 0.45 * h:
            rows[-1]["words"].append(w)
            rows[-1]["bottom"] = max(rows[-1]["bottom"], w["bottom"])
        else:
            rows.append({"top": w["top"], "bottom": w["bottom"], "words": [w]})
    for r in rows:
        r["words"].sort(key=lambda w: w["x0"])

    def line(ws, r):
        return {"top": r["top"], "bottom": r["bottom"], "text": " ".join(w["text"] for w in ws)}

    gutters = _find_gutters(words, width, h)
    if not gutters:
        return _group_paragraphs([line(r["words"], r) for r in rows], h, max_chars)

    bounds = [float("-inf"), *gutters, float("inf")]

    def col_of(w):  # column index, or None if the word straddles a gutter
        return next((i for i in range(len(bounds) - 1) if w["x0"] >= bounds[i] and w["x1"] <= bounds[i + 1]), None)

    gaps = sorted(b["x0"] - a["x1"] for r in rows for a, b in zip(r["words"], r["words"][1:])
                  if 0 < b["x0"] - a["x1"] < 2 * h)
    space = gaps[len(gaps) // 2] if gaps else 2.5  # typical space between two words on this page
    out: list[str] = []
    cols: list[list[dict]] = [[] for _ in range(len(bounds) - 1)]

    def flush():
        for c in cols:
            out.extend(_group_paragraphs(c, h, max_chars))
            c.clear()

    for r in rows:
        idx = [col_of(w) for w in r["words"]]
        if None in idx and all(len(w["text"]) <= 2 for w, c in zip(r["words"], idx) if c is None) \
                and any(c is not None for c in idx):  # 1-2 character OCR specks inside a gutter
            r["words"] = [w for w, c in zip(r["words"], idx) if c is not None]
            idx = [c for c in idx if c is not None]
        crosses = None in idx or any(  # ordinary word spacing across a gutter: one full-width line
            ca != cb and b["x0"] - a["x1"] <= 1.2 * space
            for a, b, ca, cb in zip(r["words"], r["words"][1:], idx, idx[1:]))
        if crosses:
            flush()
            out.extend(_group_paragraphs([line(r["words"], r)], h, max_chars))
            continue
        for i in sorted(set(idx)):
            cols[i].append(line([w for w, c in zip(r["words"], idx) if c == i], r))
    flush()
    return out


def flow_lines(words: list[dict]) -> list[dict]:
    """Text lines from words in the PDF's own content-stream order (publishers write text column by column).
    A new line starts when the baseline changes or the text jumps back to the left."""
    words = [w for w in words if str(w.get("text", "")).strip()]
    if not words:
        return []
    hs = sorted(max(1.0, w["bottom"] - w["top"]) for w in words)
    h = hs[len(hs) // 2]
    lines: list[dict] = []
    for w in words:
        cur = lines[-1] if lines else None
        if cur and abs(w["top"] - cur["top"]) <= 0.45 * h and w["x0"] >= cur["x1"] - h:
            cur["words"].append(w["text"])
            cur["x1"], cur["bottom"] = w["x1"], max(cur["bottom"], w["bottom"])
        else:
            lines.append({"top": w["top"], "bottom": w["bottom"], "x1": w["x1"], "words": [w["text"]]})
    return [{"top": ln["top"], "bottom": ln["bottom"], "text": " ".join(ln["words"])} for ln in lines]


def page_paragraphs(page) -> list[str]:
    """One pdfplumber page -> paragraphs in reading order.

    1st choice: the content-stream order (correct for 1-, 2- and 3-column journal layouts and OCR scans).
    If that order looks scrambled (most of the text in short fragments), rebuild it geometrically."""
    flow = flow_lines(page.extract_words(use_text_flow=True) or [])
    if flow:
        chars = sum(len(ln["text"]) for ln in flow)
        in_long_lines = sum(len(ln["text"]) for ln in flow if len(ln["text"]) >= 25)
        if in_long_lines >= 0.5 * chars:
            hs = sorted(max(1.0, ln["bottom"] - ln["top"]) for ln in flow)
            return _group_paragraphs(flow, hs[len(hs) // 2])
    return words_to_paragraphs(page.extract_words() or [], float(page.width))


def pdf_page_paragraphs(path: str | Path) -> list[list[str]]:
    """Paragraph strings per page, in reading order (pdfplumber, MIT licence).
    Falls back to PyMuPDF only if pdfplumber is missing."""
    try:
        import pdfplumber
    except ImportError:
        return _fitz_page_paragraphs(path)
    with pdfplumber.open(str(path)) as pdf:
        return [page_paragraphs(page) for page in pdf.pages]


def _fitz_page_paragraphs(path) -> list[list[str]]:
    import fitz  # PyMuPDF (AGPL) - optional fallback only

    with fitz.open(path) as pdf:
        return [[b[4] for b in page.get_text("blocks", sort=True) if b[6] == 0 and b[4].strip()] for page in pdf]


def chunks_from_pdf(path: Path, doc_id: str, pages: list[list[str]] | None = None) -> list[Chunk]:
    pages = pages if pages is not None else pdf_page_paragraphs(path)
    chunks: list[Chunk] = []
    section = "body"
    for page_no, paras in enumerate(pages, start=1):
        for raw in paras:
            raw = raw.strip()
            first, *rest = raw.splitlines() or [""]
            sec = detect_section(first)
            if sec:
                section = sec
                raw = "\n".join(rest)
                if not raw.strip():
                    continue
            if section in STOP_SECTIONS:
                continue
            body = _clean(raw)
            if len(body) < 40:
                continue
            kind = "caption" if _CAPTION_RE.match(body) else ("abstract" if section == "abstract" else "paragraph")
            chunks.append(Chunk(f"{doc_id}::p{len(chunks)}", doc_id, body, section, page_no, kind))
    return chunks


def chunks_from_json(data, doc_id: str) -> list[Chunk]:
    """Accept common pre-parsed shapes:
    - {"sections": [{"title"/"heading": ..., "paragraphs"/"text": ...}]}
    - [{"text": ..., "section": ..., "id": ...}, ...]
    - {"title": ..., "abstract": ..., "body_text": [{"section":..,"text":..}]}  (S2ORC-like)
    """
    chunks: list[Chunk] = []

    def add(text, section="body", cid=None, kind=None):
        text = _clean(str(text))
        if len(text) < 20:
            return
        sec = normalize_section(section or "body")
        k = kind or ("abstract" if sec == "abstract" else ("caption" if _CAPTION_RE.match(text) else "paragraph"))
        chunks.append(Chunk(str(cid) if cid is not None else f"{doc_id}::p{len(chunks)}", doc_id, text, sec, None, k))

    if isinstance(data, list):
        for i, item in enumerate(data):
            if isinstance(item, str):
                add(item)
            else:
                add(item.get("text", ""), item.get("section", "body"), item.get("id") or item.get("chunk_id"))
        return chunks

    if data.get("abstract"):
        ab = data["abstract"]
        for para in (ab if isinstance(ab, list) else [ab]):
            add(para if isinstance(para, str) else para.get("text", ""), "abstract")
    for key in ("sections", "body_text", "paragraphs"):
        for sec in data.get(key, []) or []:
            if isinstance(sec, str):
                add(sec)
                continue
            title = sec.get("title") or sec.get("heading") or sec.get("section") or "body"
            paras = sec.get("paragraphs") or sec.get("text") or ""
            for p in (paras if isinstance(paras, list) else [paras]):
                add(p if isinstance(p, str) else p.get("text", ""), title)
    return chunks


def load_document(path: str | Path, doc_id: str | None = None) -> list[Chunk]:
    path = Path(path)
    doc_id = doc_id or path.stem
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        return chunks_from_pdf(path, doc_id)
    if suffix == ".json":
        return chunks_from_json(json.loads(path.read_text(encoding="utf-8")), doc_id)
    return chunks_from_text(path.read_text(encoding="utf-8", errors="ignore"), doc_id)


def split_sentences(text: str) -> list[str]:
    """Lightweight sentence splitter that respects common scientific abbreviations."""
    protected = re.sub(r"\b(e\.g|i\.e|et al|Fig|Figs|Eq|vs|approx|ca|Dr|No)\.", lambda m: m.group(0).replace(".", "<DOT>"), text)
    protected = re.sub(r"(\d)\.(\d)", r"\1<DOT>\2", protected)
    parts = re.split(r"(?<=[.!?])\s+(?=[A-Z(\[])", protected)
    return [p.replace("<DOT>", ".").strip() for p in parts if p.strip()]
