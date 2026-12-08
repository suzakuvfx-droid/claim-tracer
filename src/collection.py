"""Load a review collection: one folder per paper with paper.pdf, README.md, data/ and supplements/.

Everything the reviewer may cite is indexed here, so every citation can be checked later:
  - PDF pages (paper.pdf and supplementary PDFs)  -> cited as  file + "p.N"
  - text-like files (csv, tsv, md, txt, json, code, Rd, extensionless text such as DESCRIPTION)
                                                  -> cited as  file + "L<a>-L<b>" (1-based lines)
  - spreadsheets (xlsx/xls)                       -> cited as  file + "<Sheet>!L<a>"  (line 1 = header)
  - binary R data (.rda/.RData/.rds)              -> not cited directly: loaded in run_python, cited as run R<n>
"""
from __future__ import annotations

import hashlib
import re
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

from .parse import chunks_from_pdf, chunks_from_text, pdf_page_paragraphs
from .schema import Chunk

PAPER_FILES = ("paper.pdf", "paper.txt", "paper.md")
TEXT_EXTS = {".csv", ".tsv", ".txt", ".md", ".json", ".py", ".r", ".rd", ".ipynb", ".yaml", ".yml", ".tex", ".log",
             ".sh"}
SHEET_EXTS = {".xlsx", ".xls"}
R_DATA_EXTS = {".rda", ".rdata", ".rds"}   # binary R objects: loaded in run_python with the rdata package
# Binary data formats from other fields: never read as text; list_files/read_file say how to load each in run_python.
BINARY_LOADERS = {
    ".parquet": "pandas.read_parquet(path)",
    ".feather": "pandas.read_feather(path)",
    ".arrow": "pyarrow.ipc.open_file(path).read_all().to_pandas()",
    ".dta": "pandas.read_stata(path)",
    ".sav": "pandas.read_spss(path)",
    ".zsav": "pandas.read_spss(path)",
    ".por": "pyreadstat.read_por(path)",
    ".sas7bdat": "pandas.read_sas(path)",
    ".xpt": "pandas.read_sas(path, format='xport')",
    ".mat": "scipy.io.loadmat(path) (MATLAB v7.3 files are HDF5: h5py.File(path))",
    ".h5": "h5py.File(path)",
    ".hdf5": "h5py.File(path)",
    ".hdf": "h5py.File(path)",
    ".nc": "h5py.File(path) (netCDF4) or scipy.io.netcdf_file(path) (netCDF3)",
    ".npy": "numpy.load(path)",
    ".npz": "numpy.load(path)",
    ".pkl": "pandas.read_pickle(path)",
    ".pickle": "pandas.read_pickle(path)",
    ".zip": "zipfile.ZipFile(path).extractall('unzipped')",
    ".gz": "gzip.open(path, 'rt') (pandas.read_csv reads .csv.gz directly)",
    ".bz2": "bz2.open(path, 'rt')",
    ".xz": "lzma.open(path, 'rt')",
    ".tar": "tarfile.open(path).extractall('unzipped', filter='data')",
    ".tgz": "tarfile.open(path).extractall('unzipped', filter='data')",
}
BINARY_EXTS = set(BINARY_LOADERS) | SHEET_EXTS | R_DATA_EXTS | {
    ".pdf", ".docx", ".doc", ".pptx", ".ppt", ".odt", ".png", ".jpg", ".jpeg", ".gif", ".tif", ".tiff", ".bmp",
    ".svg", ".eps", ".mp4", ".avi", ".wav", ".exe", ".dll", ".so", ".whl", ".7z", ".rar"}
SKIP_DIRS = {"__pycache__", ".git", ".ipynb_checkpoints", "_runs"}


def is_text_file(path: Path) -> bool:
    """Text files the reviewer can read and cite by line, from any field: known text extensions, and any other
    file (MATLAB .m, Stata .do, FASTA, .dat, DESCRIPTION, ...) whose first 8 KB look like text: no NUL byte and
    almost no control characters. Known binary formats never count as text."""
    ext = path.suffix.lower()
    if ext in TEXT_EXTS:
        return True
    if ext in BINARY_EXTS or not path.is_file():
        return False
    with path.open("rb") as f:
        head = f.read(8192)
    if b"\x00" in head:
        return False
    control = sum(1 for c in head if c < 32 and c not in (9, 10, 12, 13))
    return control <= len(head) * 0.01


@dataclass
class SourceFile:
    rel: str            # posix path relative to the paper folder, e.g. "data/table_3.csv"
    kind: str           # paper | readme | data | supplement | other
    size: int
    sha1: str = ""


@dataclass
class PaperBundle:
    paper_id: str                       # short id used in citations, e.g. "01_Meigs_2008"
    folder: Path
    title: str = ""
    readme: str = ""
    paper_file: Path | None = None
    files: list[SourceFile] = field(default_factory=list)
    chunks: list[Chunk] = field(default_factory=list)            # searchable passages (paper + supplements + docs)
    page_text: dict[str, list[str]] = field(default_factory=dict)  # rel pdf path -> text of each page

    @property
    def n_pages(self) -> int:
        return len(self.page_text.get(self.paper_file.name, [])) if self.paper_file else 0

    def file(self, rel: str) -> SourceFile | None:
        rel = normalize_rel(rel)
        return next((f for f in self.files if f.rel == rel), None)


def normalize_rel(rel: str) -> str:
    rel = str(rel).strip().replace("\\", "/")
    rel = re.sub(r"^\./", "", rel)
    return rel.lstrip("/")


def short_id(folder_name: str) -> str:
    """'01_Meigs_2008_Type_2_Diabetes' -> '01_Meigs_2008' (number_author_year)."""
    parts = folder_name.split("_")
    if len(parts) >= 3 and parts[0].isdigit() and parts[2][:4].isdigit():
        return "_".join(parts[:3])
    return folder_name[:40]


def find_paper_folders(root: str | Path) -> list[Path]:
    root = Path(root)
    if any((root / n).exists() for n in PAPER_FILES):
        return [root]
    found = {p.parent for n in PAPER_FILES for p in root.rglob(n)}
    # a paper.* file inside a paper folder (e.g. supplements/paper.pdf) belongs to that paper, not to a new one
    return sorted(f for f in found if not any(g in f.parents for g in found))


def unique_ids(folders: list[Path]) -> list[str]:
    """short_id for each folder; where two folders share one, their full names (and a counter if still equal),
    so no paper's dossier is ever written over another's."""
    ids = [short_id(f.name) for f in folders]
    ids = [f.name if ids.count(i) > 1 else i for i, f in zip(ids, folders)]
    seen: dict[str, int] = {}
    out = []
    for i in ids:
        seen[i] = seen.get(i, 0) + 1
        out.append(i if seen[i] == 1 else f"{i}_{seen[i]}")
    return out


def matches(folder_name: str, wanted: str) -> bool:
    """--papers filter: folder prefix or short id; a number also matches without its leading zeros (7 -> 07_...)."""
    if folder_name.startswith(wanted) or short_id(folder_name) == wanted:
        return True
    num = re.match(r"\d+", folder_name)
    return wanted.isdigit() and num is not None and int(num.group()) == int(wanted)


def _kind(rel: str) -> str:
    low = rel.lower()
    if low in PAPER_FILES:
        return "paper"
    if low == "readme.md":
        return "readme"
    if low.startswith("data/"):
        return "data"
    if low.startswith("supplement"):
        return "supplement"
    return "other"


def _sha1(path: Path, limit: int = 200_000_000) -> str:
    if path.stat().st_size > limit:
        return ""
    h = hashlib.sha1(usedforsecurity=False)  # file identity, not security
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def docx_text(path: Path) -> str:
    """Minimal .docx text extraction (no extra dependency)."""
    with zipfile.ZipFile(path) as z:
        xml = z.read("word/document.xml").decode("utf-8", "ignore")
    xml = re.sub(r"</w:p>", "\n", xml)
    return re.sub(r"<[^>]+>", "", xml)


def load_bundle(folder: str | Path, max_supp_pdf_pages: int = 300, paper_id: str | None = None) -> PaperBundle:
    folder = Path(folder)
    b = PaperBundle(paper_id=paper_id or short_id(folder.name), folder=folder)
    for p in sorted(folder.rglob("*")):
        if not p.is_file() or any(part in SKIP_DIRS for part in p.relative_to(folder).parts):
            continue
        rel = p.relative_to(folder).as_posix()
        b.files.append(SourceFile(rel, _kind(rel), p.stat().st_size, _sha1(p)))

    readme = folder / "README.md"
    if readme.exists():
        b.readme = readme.read_text(encoding="utf-8", errors="ignore")
        m = re.search(r"^#\s+(.+)$", b.readme, re.MULTILINE)
        b.title = m.group(1).strip() if m else ""
        b.chunks += chunks_from_text(b.readme, "README.md")
    b.title = b.title or folder.name

    for name in PAPER_FILES:
        if (folder / name).exists():
            b.paper_file = folder / name
            break

    for f in b.files:
        path = folder / f.rel
        ext = path.suffix.lower()
        try:
            if ext == ".pdf" and (f.kind == "paper" or f.size < 60_000_000):
                pages = pdf_page_paragraphs(path)
                if f.kind != "paper" and len(pages) > max_supp_pdf_pages:
                    pages = pages[:max_supp_pdf_pages]
                b.page_text[f.rel] = ["\n".join(ps) for ps in pages]
                b.chunks += chunks_from_pdf(path, f.rel, pages)
            elif f.kind == "paper":  # paper.txt / paper.md (tests, pre-extracted text)
                text = path.read_text(encoding="utf-8", errors="ignore")
                b.page_text[f.rel] = [text]
                b.chunks += [Chunk(c.chunk_id, c.doc_id, c.text, c.section, 1, c.kind)
                             for c in chunks_from_text(text, f.rel)]
            elif (ext in {".md", ".txt", ".rd"} or (not ext and is_text_file(path))) and f.kind != "readme" \
                    and f.size < 2_000_000:
                b.chunks += chunks_from_text(path.read_text(encoding="utf-8", errors="ignore"), f.rel)
            elif ext == ".docx":
                b.chunks += chunks_from_text(docx_text(path), f.rel)
        except Exception as e:  # a broken supplement must not stop the review  # noqa: BLE001
            print(f"[{b.paper_id}] could not index {f.rel}: {e}")
    return b


def load_collection(root: str | Path, only: list[str] | None = None) -> list[PaperBundle]:
    folders = find_paper_folders(root)
    ids = dict(zip(folders, unique_ids(folders)))  # ids from the whole collection: a filter never changes them
    if only:
        folders = [f for f in folders if any(matches(f.name, o) or ids[f] == o for o in only)]
    return [load_bundle(f, paper_id=ids[f]) for f in folders]


def read_root_docs(root: str | Path) -> str:
    """Collection-level README / sources.csv (paper titles, DOIs), shown to the summary step."""
    root = Path(root)
    out = []
    for name in ("README.md", "sources.csv"):
        p = root / name
        if p.exists():
            out.append(f"## {name}\n" + p.read_text(encoding="utf-8", errors="ignore")[:20_000])
    return "\n\n".join(out)
