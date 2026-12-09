"""Generate notebooks/kaggle_review.ipynb and kaggle_upload/claim-tracer-src.zip.

  python scripts/build_review_notebook.py
"""
import json
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

REPO = "https://github.com/suzakuvfx-droid/claim-tracer"
FIND_CODE = """import glob, os, shutil, subprocess, sys
INPUT, CODE_DIR = '/kaggle/input', '/kaggle/working'
REPO = '""" + REPO + """'
def find(name):
    hits = glob.glob(f'{INPUT}/**/{name}', recursive=True)
    return hits[0] if hits else None
p = find('review.py')  # the claim-tracer-src dataset, if it was added with Add Input
if not p:  # otherwise the public repository (Internet is on anyway, for the Claude API)
    clone = f'{CODE_DIR}/claim-tracer'
    if not os.path.exists(f'{clone}/src/review.py'):
        subprocess.run(['git', 'clone', '--depth', '1', REPO, clone], check=True)
    p = f'{clone}/src/review.py'
os.makedirs(f'{CODE_DIR}/src', exist_ok=True)
for f in glob.glob(os.path.join(os.path.dirname(p), '*.py')):
    shutil.copy(f, f'{CODE_DIR}/src/')
open(f'{CODE_DIR}/src/__init__.py', 'a').close()
sys.path.insert(0, CODE_DIR)
for pkg in ('anthropic', 'pdfplumber', 'openpyxl', 'xlrd', 'rdata', 'pyarrow', 'pyreadstat', 'h5py', 'sympy'):
    try:
        __import__(pkg)
    except ImportError:
        subprocess.run([sys.executable, '-m', 'pip', 'install', '-q', pkg], check=True)
print('Code loaded from', os.path.dirname(p))"""

CELLS = [
    ("md", """# Claim Tracer: an AI reviewer that tries to reproduce scientific papers (AI Robotix Hackathon)
For every paper in the collection the agent reads `paper.pdf`, `README.md`, `data/` and `supplements/`,
re-runs the analysis in Python, compares its numbers with the reported ones and writes a review dossier in which
every finding cites its source (file and page or line, or the analysis run). Then it writes a collection summary.

Setup, in the right panel:
1. In *Add Input*, add the paper collection (e.g. `AI_Robotix_Hackathon_Papers`). The code is cloned from the public
   repository; to use a fixed copy instead, also add the `claim-tracer-src` dataset (`kaggle_upload/claim-tracer-src.zip`).
2. In *Add-ons > Secrets*, add `ANTHROPIC_API_KEY` and tick it for this notebook. Without it the free local model (Qwen2.5-7B, needs GPU T4) is used.
3. In *Settings*, turn Internet on. It is used to get the code and reach the Claude API; the agent itself has no web access and only uses the supplied files."""),
    ("code", "# 1) Load the code\n" + FIND_CODE),
    ("code", """# 2) API key from Kaggle Secrets (never written in the notebook)
try:
    from kaggle_secrets import UserSecretsClient
    os.environ['ANTHROPIC_API_KEY'] = UserSecretsClient().get_secret('ANTHROPIC_API_KEY')
    print('Claude (Anthropic API) will review the papers (key loaded from Kaggle Secrets).')
except Exception as e:
    print('No ANTHROPIC_API_KEY secret: the local model fallback (Qwen2.5-7B on GPU) will be used.', e)"""),
    ("code", """# 3) Find the collection (any folder whose sub-folders contain paper.pdf)
papers = sorted(glob.glob('/kaggle/input/**/paper.pdf', recursive=True))
if not papers:
    raise FileNotFoundError('No paper.pdf under /kaggle/input. Add the paper collection with Add Input (right panel), '
                            'wait until it is listed under Input, then Run All again.')
COLLECTION = os.path.commonpath([os.path.dirname(os.path.dirname(p)) for p in papers])
print(len(papers), 'papers in', COLLECTION)
for p in papers:
    print(' -', os.path.basename(os.path.dirname(p)))"""),
    ("code", """# 4) Review. PAPERS = ['01'] reviews only the first paper (cheap test); None = all papers.
from src.config import Config
from src.review import review_collection
PAPERS = None
cfg = Config().update({
    'claude_effort': 'high',        # low | medium | high | xhigh | max
    'agent_max_turns': 30,          # tool rounds per paper
    'max_cost_per_paper': 5.0,      # USD hard cap per paper (the agent is told to wrap up at 80%)
    'dossier_language': 'English',  # or 'Spanish'
    'parallel_papers': 1,           # e.g. 3: papers at the same time (same cost, less wall time)
})
details = review_collection(COLLECTION, '/kaggle/working/outputs', cfg, only=PAPERS)
print(json.dumps(details['total'], indent=1))""".replace("from src.config", "import json\nfrom src.config")),
    ("code", """# 5) Read the results
from IPython.display import Markdown, display
display(Markdown(open('/kaggle/working/outputs/collection_summary.md', encoding='utf-8').read()))
for f in sorted(glob.glob('/kaggle/working/outputs/dossiers/*.md'))[:1]:
    display(Markdown(open(f, encoding='utf-8').read()))"""),
    ("code", """# 6) Download everything (outputs.zip, in the Output tab)
shutil.make_archive('/kaggle/working/outputs', 'zip', '/kaggle/working/outputs')
print('outputs.zip ready')"""),
]


def to_cell(kind, src):
    lines = src.splitlines(keepends=True)
    if kind == "md":
        return {"cell_type": "markdown", "metadata": {}, "source": lines}
    return {"cell_type": "code", "metadata": {}, "execution_count": None, "outputs": [], "source": lines}


def main():
    nb = {"cells": [to_cell(k, s) for k, s in CELLS], "metadata": {
        "kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
        "language_info": {"name": "python"}}, "nbformat": 4, "nbformat_minor": 5}
    out = ROOT / "notebooks" / "kaggle_review.ipynb"
    out.write_text(json.dumps(nb, indent=1, ensure_ascii=False), encoding="utf-8")
    for kind, src in CELLS:  # syntax check of every code cell
        if kind == "code":
            compile(src, "cell", "exec")
    z = ROOT / "kaggle_upload" / "claim-tracer-src.zip"
    z.parent.mkdir(exist_ok=True)
    with zipfile.ZipFile(z, "w", zipfile.ZIP_DEFLATED) as zf:
        for f in sorted((ROOT / "src").glob("*.py")) + sorted((ROOT / "scripts").glob("*.py")):
            zf.write(f, f"{f.parent.name}/{f.name}")
    print(f"Wrote {out} and {z}")


if __name__ == "__main__":
    main()
