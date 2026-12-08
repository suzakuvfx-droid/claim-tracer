"""Tools the reviewing agent can call. They only touch the paper's own folder (no internet, no other papers).

  list_files()                       -> folder tree, table shapes/columns, PDF page counts
  read_file(path, start_line, num_lines, page, sheet) -> numbered lines / PDF page text
  search(query, k)                   -> best passages from paper, supplements and docs, with citable locations
  run_python(code)                   -> runs a script on a scratch COPY of the folder; returns stdout/stderr as run R<n>

run_python executes code written by the model, so it runs in a separate process, in a temporary copy
of the folder, with a time limit and an environment stripped of API keys and other secrets.
"""
from __future__ import annotations

import itertools
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from .collection import (
    BINARY_LOADERS,
    R_DATA_EXTS,
    SHEET_EXTS,
    PaperBundle,
    is_text_file,
    normalize_rel,
)
from .config import Config
from .schema import Claim

MAX_TOOL_CHARS = 12_000

def _installed(names=("pandas", "numpy", "scipy", "statsmodels", "scikit-learn", "sympy", "openpyxl", "rdata",
                      "pyarrow", "pyreadstat", "h5py")) -> str:
    """Versions run_python will really have: the model writes code for them, not for older APIs it remembers."""
    from importlib.metadata import PackageNotFoundError, version
    found = []
    for n in names:
        try:
            found.append(f"{n} {version(n)}")
        except PackageNotFoundError:
            pass
    return ", ".join(found)


TOOL_SPECS = [
    {
        "name": "list_files",
        "description": "List every file in this paper's folder (paper.pdf, README.md, data/, supplements/) with size, "
                       "PDF page counts, and rows/columns of each table. Call this first.",
        "input_schema": {"type": "object", "properties": {}, "required": []},
    },
    {
        "name": "read_file",
        "description": "Read part of a file with line numbers (use these numbers in citations, e.g. locator 'L12-L15'). "
                       "For PDFs pass `page` (1-based PDF page index). For spreadsheets pass `sheet` (default: first); "
                       "line 1 is the first row. Large files: read in windows with start_line/num_lines (max 200).",
        "input_schema": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Path relative to the paper folder, e.g. data/table_3.csv"},
                "start_line": {"type": "integer", "description": "First line to show (1-based). Default 1."},
                "num_lines": {"type": "integer", "description": "How many lines (default 80, max 200)."},
                "page": {"type": "integer", "description": "PDF page to read (1-based)."},
                "sheet": {"type": "string", "description": "Spreadsheet sheet name."},
            },
            "required": ["path"],
        },
    },
    {
        "name": "search",
        "description": "Keyword search over the paper, its supplements and documentation. Returns passages with their "
                       "file and page so they can be cited.",
        "input_schema": {
            "type": "object",
            "properties": {"query": {"type": "string"}, "k": {"type": "integer", "description": "Results (default 5)"}},
            "required": ["query"],
        },
    },
    {
        "name": "run_python",
        "description": "Run a Python 3 script to reproduce an analysis. Working directory = a scratch copy of the paper "
                       "folder (so open 'data/...' or 'supplements/...'). Installed: " + _installed() + ". Write code "
                       "for these versions: APIs they removed fail (DataFrame.applymap is gone in pandas 3: use "
                       "DataFrame.map). Spreadsheets: pandas.read_excel (.xlsx and .xls). R data "
                       "(.rda/.RData): import rdata; objs = rdata.read_rda(path) gives a dict of pandas DataFrames "
                       "(.rds: rdata.read_rds). Other formats: Parquet/Feather pandas.read_parquet/read_feather, "
                       "Stata pandas.read_stata, SPSS pandas.read_spss, SAS pandas.read_sas, MATLAB "
                       "scipy.io.loadmat (v7.3: h5py), HDF5/netCDF4 h5py.File, NumPy numpy.load, archives zipfile / "
                       "tarfile / gzip (extract inside this folder). Code by the authors in R, MATLAB, Stata, Julia "
                       "or other languages cannot run here: read it and re-implement the computation in Python. "
                       "Network access, other programs and files outside this folder "
                       "are blocked. Each call is a fresh process: save intermediate "
                       "results to files if needed. PRINT every number you want to compare. Returns stdout/stderr "
                       "and a run id (R1, R2, ...) that you can cite as a source.",
        "input_schema": {
            "type": "object",
            "properties": {
                "code": {"type": "string", "description": "Complete Python script."},
                "purpose": {"type": "string", "description": "One line: what this run checks (e.g. 'recompute AUC in Table 3')."},
            },
            "required": ["code"],
        },
    },
]


def tool_specs(eager: bool = False) -> list[dict]:
    specs = json.loads(json.dumps(TOOL_SPECS))
    if eager:
        for s in specs:
            s["eager_input_streaming"] = True
    return specs


# ---------------------------------------------------------------- file helpers (shared with citations.py)
@lru_cache(maxsize=64)
def _sheet_lines(path_str: str, mtime: float) -> dict[str, list[str]]:
    import pandas as pd

    sheets = pd.read_excel(path_str, sheet_name=None, header=None, dtype=str)
    out = {}
    for name, df in sheets.items():
        df = df.fillna("")
        out[str(name)] = [",".join(str(v) for v in row) for row in df.itertuples(index=False)]
    return out


def sheet_lines(path: Path) -> dict[str, list[str]]:
    return _sheet_lines(str(path), path.stat().st_mtime)


@lru_cache(maxsize=16)
def _r_data_summary(path_str: str, mtime: float) -> str:
    import rdata

    objs = rdata.read_rds(path_str) if path_str.lower().endswith(".rds") else rdata.read_rda(path_str)
    if not isinstance(objs, dict):
        objs = {"(object)": objs}
    parts = []
    for name, obj in list(objs.items())[:20]:
        shape = getattr(obj, "shape", None)
        cols = [str(c) for c in getattr(obj, "columns", [])]
        desc = f"{name}: {type(obj).__name__}" + (f" {shape[0]} rows x {shape[1]} cols" if shape and len(shape) == 2
                                                    else f" shape {shape}" if shape else "")
        if cols:
            desc += " [" + ", ".join(cols[:12]) + (", ..." if len(cols) > 12 else "") + "]"
        parts.append(desc)
    return "; ".join(parts)


@lru_cache(maxsize=32)
def _binary_summary(path_str: str, mtime: float) -> str:
    """Shape of a binary data file read from its metadata only (never unpickled or executed): rows/columns of
    Parquet and Stata/SPSS/SAS tables, arrays in .npy/.mat/HDF5, members of an archive."""
    ext = Path(path_str).suffix.lower()

    def cols(names, more=""):
        names = [str(n) for n in names]
        return ", ".join(names[:25]) + (", ..." if len(names) > 25 else "") + more

    if ext == ".parquet":
        import pyarrow.parquet as pq

        meta = pq.ParquetFile(path_str).metadata
        return f"{meta.num_rows} rows, {meta.num_columns} columns: {cols(meta.schema.names)}"
    if ext in {".dta", ".sav", ".zsav", ".por", ".sas7bdat", ".xpt"}:
        import pyreadstat

        reader = {".dta": pyreadstat.read_dta, ".por": pyreadstat.read_por, ".sas7bdat": pyreadstat.read_sas7bdat,
                  ".xpt": pyreadstat.read_xport}.get(ext, pyreadstat.read_sav)
        _, meta = reader(path_str, metadataonly=True)
        return f"{meta.number_rows} rows, {meta.number_columns} columns: {cols(meta.column_names)}"
    if ext == ".npy":
        import numpy as np

        arr = np.load(path_str, mmap_mode="r", allow_pickle=False)
        return f"array {arr.dtype} shape {arr.shape}"
    if ext == ".npz":
        import numpy as np

        with np.load(path_str, allow_pickle=False) as z:
            return "arrays: " + cols(z.files)
    if ext == ".mat":
        try:
            import scipy.io

            return "variables: " + cols(f"{n} {'x'.join(map(str, s))} {c}" for n, s, c in scipy.io.whosmat(path_str))
        except (NotImplementedError, ValueError):  # MATLAB v7.3 = HDF5
            pass
    if ext in {".mat", ".h5", ".hdf5", ".hdf", ".nc"}:
        import h5py

        with h5py.File(path_str, "r") as f:
            return "datasets: " + cols(f"{k} {getattr(f[k], 'shape', '')}".strip() for k in f)
    if ext == ".zip":
        import zipfile

        with zipfile.ZipFile(path_str) as z:
            names = [n for n in z.namelist() if not n.endswith("/")]
        return f"{len(names)} files: {cols(names[:40], ', ...' if len(names) > 40 else '')}"
    if ext in {".tar", ".tgz"} or path_str.lower().endswith(".tar.gz"):
        import tarfile

        with tarfile.open(path_str) as t:
            names = [m.name for m in t.getmembers() if m.isfile()]
        return f"{len(names)} files: {cols(names[:40], ', ...' if len(names) > 40 else '')}"
    return ""


def binary_hint(path: Path) -> str:
    """How to open a binary data file in run_python, with its shape when the metadata can be read."""
    ext = path.suffix.lower()
    loader = BINARY_LOADERS.get(ext)
    if not loader:
        return ""
    try:
        summary = _binary_summary(str(path), path.stat().st_mtime)
    except Exception:  # a missing reader or an odd file must not break the listing  # noqa: BLE001
        summary = ""
    return (f"{summary}; " if summary else "") + f"binary {ext[1:]} file, open it in run_python with {loader}"


def _has_nul(path: Path) -> bool:
    with path.open("rb") as f:
        return b"\x00" in f.read(8192)


def r_data_summary(path: Path) -> str:
    """Objects inside a binary R data file, e.g. 'GeneAlterGBM: DataFrame 875 rows x 7 cols [Gene, ...]'."""
    return _r_data_summary(str(path), path.stat().st_mtime)


@lru_cache(maxsize=512)
def _encoding(path: str, size: int, mtime: float) -> str:
    with open(path, "rb") as f:
        head = f.read(4_000_000)
    if head.startswith((b"\xff\xfe", b"\xfe\xff")):  # UTF-16 BOM: Excel's "Unicode text", PowerShell exports
        return "utf-16"
    try:
        head.decode("utf-8")
    except UnicodeDecodeError as e:
        if e.start < len(head) - 3:  # not only a character cut at the end of the sample
            return "cp1252"  # Windows/Excel exports from Europe and the Americas ("año", "größe", "µg")
    return "utf-8-sig"  # -sig: no BOM in the first header


def text_encoding(path: Path) -> str:
    """Encoding of a text file, the same for reading, listing and checking citations: utf-8 (with or without BOM),
    utf-16 (BOM) or cp1252 when the bytes are not valid utf-8."""
    st = path.stat()
    return _encoding(str(path), st.st_size, st.st_mtime)


def text_lines(path: Path, start: int = 1, n: int | None = None) -> list[str]:
    """Lines start..start+n-1 (1-based) without loading huge files into memory."""
    with path.open(encoding=text_encoding(path), errors="replace") as f:
        it = itertools.islice(f, start - 1, None if n is None else start - 1 + n)
        return [l.rstrip("\r\n") for l in it]


def file_lines(path: Path, sheet: str | None = None) -> tuple[list[str], str | None]:
    """All lines of a text/table file (capped) and the sheet actually used."""
    if path.suffix.lower() in SHEET_EXTS:
        sheets = sheet_lines(path)
        name = sheet if sheet in sheets else next(iter(sheets), None)
        return (sheets.get(name, []) if name else []), name
    if path.stat().st_size > 300_000_000:
        return text_lines(path, 1, 200_000), None
    return text_lines(path), None


def _count_lines(path: Path) -> int | None:
    if path.stat().st_size > 300_000_000:
        return None
    with path.open("rb") as f:
        return sum(1 for _ in f)


def _clip(text: str, limit: int = MAX_TOOL_CHARS) -> str:
    if len(text) <= limit:
        return text
    head = text[: limit * 2 // 3]
    tail = text[-limit // 3:]
    return f"{head}\n... [{len(text) - limit} characters omitted] ...\n{tail}"


def safe_env() -> dict[str, str]:
    """Minimal environment for untrusted analysis code: no API keys, tokens or secrets."""
    keep = {"PATH", "SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "COMSPEC", "TEMP", "TMP", "TMPDIR", "HOME", "USERPROFILE",
            "APPDATA", "LOCALAPPDATA", "LANG", "LC_ALL", "PROCESSOR_ARCHITECTURE", "NUMBER_OF_PROCESSORS",
            "LD_LIBRARY_PATH", "CONDA_PREFIX", "VIRTUAL_ENV", "PYTHONPATH"}
    env = {k: v for k, v in os.environ.items() if k.upper() in keep}
    env.update({"PYTHONIOENCODING": "utf-8", "MPLBACKEND": "Agg", "PYTHONDONTWRITEBYTECODE": "1",
                "OMP_NUM_THREADS": "4", "HF_HUB_OFFLINE": "1"})
    return env


# ---------------------------------------------------------------- toolbox
@dataclass
class Run:
    run_id: str
    purpose: str
    code: str
    stdout: str
    stderr: str
    returncode: int
    seconds: float


@dataclass
class Toolbox:
    bundle: PaperBundle
    cfg: Config
    runs: dict[str, Run] = field(default_factory=dict)
    calls: list[dict] = field(default_factory=list)
    _workdir: Path | None = None
    _retriever: object = None

    # -- lifecycle
    @property
    def workdir(self) -> Path:
        if self._workdir is None:
            base = Path(tempfile.mkdtemp(prefix=f"review_{self.bundle.paper_id}_"))
            self._workdir = base / "work"
            shutil.copytree(self.bundle.folder, self._workdir, ignore=shutil.ignore_patterns("_runs", "__pycache__"))
            (self._workdir / "_runs").mkdir(exist_ok=True)
        return self._workdir

    def cleanup(self):
        if self._workdir is not None:
            shutil.rmtree(self._workdir.parent, ignore_errors=True)
            self._workdir = None

    # -- dispatch
    def call(self, name: str, args: dict) -> tuple[str, bool]:
        """Run one tool. Returns (text result, is_error)."""
        t0 = time.time()
        logged = args if isinstance(args, dict) else {"_raw": str(args)[:200]}
        try:
            fn = {"list_files": self.list_files, "read_file": self.read_file,
                  "search": self.search, "run_python": self.run_python}.get(name)
            if fn is None:
                return f"Unknown tool {name!r}. Tools: list_files, read_file, search, run_python.", True
            err = _validate(name, args)
            if err:
                return f"Invalid input for {name}: {err}. Send the call again with valid arguments.", True
            out = fn(**args)
            return _clip(out), False
        except Exception as e:  # tool errors go back to the model, they never crash the review  # noqa: BLE001
            return f"{type(e).__name__}: {e}", True
        finally:
            self.calls.append({"tool": name, "args": {k: (v if k != "code" else f"<{len(str(v))} chars>")
                                                      for k, v in logged.items()},
                               "seconds": round(time.time() - t0, 2)})

    # -- tools
    def list_files(self) -> str:
        rows = [f"Folder of paper {self.bundle.paper_id}: {self.bundle.title}"]
        for f in self.bundle.files:
            path = self.bundle.folder / f.rel
            info = f"{f.size / 1024:,.0f} KB"
            ext = path.suffix.lower()
            try:
                if f.rel in self.bundle.page_text:
                    info += f", {len(self.bundle.page_text[f.rel])} pages"
                elif ext in {".csv", ".tsv"}:
                    sep = "\t" if ext == ".tsv" else ","
                    header = text_lines(path, 1, 1)
                    cols = header[0].split(sep) if header else []
                    n = _count_lines(path)
                    info += f", {n - 1 if n else '?'} data rows, {len(cols)} columns: {', '.join(cols[:25])}"
                    if len(cols) > 25:
                        info += ", ..."
                    enc = text_encoding(path)
                    if enc != "utf-8-sig":  # pandas would fail or garble it: say how to load it the first time
                        info += f"; not utf-8, load with pandas.read_csv(path, encoding='{enc}')"
                elif ext in SHEET_EXTS:
                    sheets = sheet_lines(path)
                    info += "; sheets: " + "; ".join(f"{k} ({len(v)} lines)" for k, v in list(sheets.items())[:15])
                elif ext in R_DATA_EXTS:
                    info += f"; R data, load with rdata in run_python; objects: {r_data_summary(path)}"
                elif ext in BINARY_LOADERS:
                    info += f"; {binary_hint(path)}"
            except Exception as e:  # inspection is best effort; the file is listed anyway  # noqa: BLE001
                info += f" (could not inspect: {e})"
            rows.append(f"- {f.rel}  [{f.kind}] {info}")
        return "\n".join(rows)

    def read_file(self, path: str, start_line: int = 1, num_lines: int = 80, page: int | None = None,
                  sheet: str | None = None) -> str:
        rel = normalize_rel(path)
        full = (self.bundle.folder / rel).resolve()
        if not full.is_relative_to(self.bundle.folder.resolve()) or not full.is_file():
            return f"File not found: {rel}. Use list_files to see valid paths."
        if rel in self.bundle.page_text:
            pages = self.bundle.page_text[rel]
            p = page or 1
            if not 1 <= p <= len(pages):
                return f"{rel} has {len(pages)} pages; page {p} does not exist."
            return f"{rel} — page {p} of {len(pages)} (cite locator 'p.{p}')\n\n{pages[p - 1]}"
        start = max(1, int(start_line or 1))
        n = max(1, min(int(num_lines or 80), 200))
        if full.suffix.lower() in SHEET_EXTS:
            lines, used = file_lines(full, sheet)
            window = lines[start - 1:start - 1 + n]
            head = f"{rel} sheet '{used}' ({len(lines)} lines; cite locator '{used}!L<a>-L<b>')"
        elif full.suffix.lower() == ".docx":
            from .collection import docx_text
            all_lines = docx_text(full).splitlines()
            window, head = all_lines[start - 1:start - 1 + n], f"{rel} ({len(all_lines)} lines)"
        elif full.suffix.lower() in R_DATA_EXTS:
            return (f"{rel} is binary R data, not text. Objects: {r_data_summary(full)}. Load it in run_python: "
                    f"import rdata; objs = rdata.read_rda({rel!r})  # dict name -> pandas DataFrame")
        elif full.suffix.lower() in BINARY_LOADERS:
            return f"{rel} is not text: {binary_hint(full)} (path {rel!r}). Cite the run that loads it."
        elif not is_text_file(full) and _has_nul(full):
            return f"{rel} is a binary file ({full.stat().st_size:,} bytes); inspect it with run_python if needed."
        else:
            window = text_lines(full, start, n)
            head = f"{rel} (cite locator 'L<a>-L<b>')"
        body = "\n".join(f"{start + i:>6}| {l[:400]}{' …' if len(l) > 400 else ''}" for i, l in enumerate(window))
        return f"{head}\n{body}" if window else f"{head}\n(no lines at {start})"

    def search(self, query: str, k: int = 5) -> str:
        if not self.bundle.chunks:
            return "Nothing indexed for search (no text could be extracted). Read the files directly."
        if self._retriever is None:
            from .retrieve import Retriever

            cfg = Config().update({"use_dense": False, "use_reranker": False, "verbose": False})
            self._retriever = Retriever(self.bundle.chunks, cfg)
        k = max(1, min(int(k or 5), 10))
        self._retriever.cfg.top_k = self._retriever.cfg.verify_k = k
        hits = self._retriever.search(Claim("q", self.bundle.paper_id, query))
        by_id = {c.chunk_id: c for c in self.bundle.chunks}
        out = []
        for h in hits[:k]:
            c = by_id.get(h.chunk_id)
            loc = f"{c.doc_id}" + (f" p.{c.page}" if c and c.page else "") + (f" [{c.section}]" if c and c.section else "")
            out.append(f"- {loc}\n  {h.text[:700]}")
        return "\n".join(out) or "No results."

    def run_python(self, code: str, purpose: str = "") -> str:
        run_id = f"R{len(self.runs) + 1}"
        script = self.workdir / "_runs" / f"{run_id}.py"
        script.write_text(code, encoding="utf-8")
        t0 = time.time()
        try:
            scratch = self.workdir / "_runs"
            env = safe_env()
            for var in ("TEMP", "TMP", "TMPDIR"):  # temp files stay inside the scratch copy
                env[var] = str(scratch / "tmp")
            env["MPLCONFIGDIR"] = str(scratch / "mpl")
            (scratch / "tmp").mkdir(exist_ok=True)
            cmd = [sys.executable, str(script)]
            if self.cfg.sandbox_guard:  # no network, no other programs, no files in the user's home
                cmd.insert(1, str(Path(__file__).with_name("sandbox_guard.py")))
            p = subprocess.run(cmd, cwd=self.workdir, env=env, capture_output=True, check=False,
                               timeout=self.cfg.run_timeout, encoding="utf-8", errors="replace")
            rc, out, err = p.returncode, p.stdout or "", p.stderr or ""
        except subprocess.TimeoutExpired as e:
            def _s(x):
                return x.decode("utf-8", "replace") if isinstance(x, bytes) else (x or "")
            rc, out, err = -1, _s(e.stdout), _s(e.stderr) + f"\nTIMEOUT: stopped after {self.cfg.run_timeout}s"
        run = Run(run_id, purpose, code, out, err, rc, round(time.time() - t0, 2))
        self.runs[run_id] = run
        return (f"Run {run_id} (exit code {rc}, {run.seconds}s). Cite it as source '{run_id}'.\n"
                f"STDOUT:\n{_clip(out, 8000) or '(empty)'}\n" + (f"STDERR:\n{_clip(err, 3000)}" if err.strip() else ""))


def _validate(name: str, args) -> str | None:
    """Tool inputs can arrive truncated/malformed when streamed eagerly: check them before running anything."""
    if not isinstance(args, dict):
        return "arguments must be a JSON object"
    need = {"read_file": {"path": str}, "search": {"query": str}, "run_python": {"code": str}}.get(name, {})
    for key, typ in need.items():
        if not isinstance(args.get(key), typ) or not args.get(key).strip():
            return f"'{key}' must be a non-empty {typ.__name__}"
    allowed = {"list_files": set(), "read_file": {"path", "start_line", "num_lines", "page", "sheet"},
               "search": {"query", "k"}, "run_python": {"code", "purpose"}}[name]
    extra = set(args) - allowed
    if extra:
        return f"unknown argument(s) {sorted(extra)}"
    for key in ("start_line", "num_lines", "page", "k"):
        if key in args and args[key] is not None and not isinstance(args[key], int):
            try:
                args[key] = int(args[key])
            except (TypeError, ValueError):
                return f"'{key}' must be an integer"
    return None
