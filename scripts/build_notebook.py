"""Generate notebooks/kaggle_pipeline.ipynb. Run: python scripts/build_notebook.py"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# Kaggle may mount datasets under different paths and may flatten uploaded zips,
# so locate the code by filename anywhere under /kaggle/input.
FIND_CODE_TEMPLATE = """import glob, json, os, shutil, sys, time
CODE_DIR = '__DEST__'
def find(name):
    hits = glob.glob(f'/kaggle/input/**/{name}', recursive=True)
    return hits[0] if hits else None
p, s = find('pipeline.py'), find('prepare_scifact.py')
if not p:
    print('\\n'.join(glob.glob('/kaggle/input/**', recursive=True)[:60]))
    raise FileNotFoundError('No encuentro el código: revisa que claim-tracer-src esté en Add Input')
os.makedirs(f'{CODE_DIR}/src', exist_ok=True); os.makedirs(f'{CODE_DIR}/scripts', exist_ok=True)
for f in glob.glob(os.path.join(os.path.dirname(p), '*.py')):
    if os.path.basename(f) not in ('prepare_scifact.py', 'build_notebook.py'):
        shutil.copy(f, f'{CODE_DIR}/src/')
open(f'{CODE_DIR}/src/__init__.py', 'a').close()
if s:
    shutil.copy(s, f'{CODE_DIR}/scripts/')
sys.path.insert(0, CODE_DIR); sys.path.insert(0, f'{CODE_DIR}/scripts')
print('Código encontrado en:', os.path.dirname(p))"""
FIND_CODE = FIND_CODE_TEMPLATE.replace("__DEST__", "/kaggle/working")

cells = [
    ("md", """# Claim Tracer, primera versión: de cada afirmación a su evidencia (AI Robotix Hackathon)
Lee artículos científicos, extrae los hallazgos y rastrea cada uno hasta su evidencia (APOYA / CONTRADICE / INSUFICIENTE).

Antes de correr, agrega en el panel derecho, con *Add Input*:
1. El dataset de la competencia.
2. Tu dataset `claim-tracer-src` (el código).
3. Los modelos para trabajar sin internet: *Add Input > Your Work > Notebooks >* `kaggle-save-models` (su output con los modelos).

En *Settings > Accelerator* elige GPU T4 x2. Funciona con Internet encendido o apagado."""),
    ("code", """# 1) Rutas: ajusta estas 3 líneas según dónde estén los datos
import glob, os, sys
COMP_DIR  = '/kaggle/input/CHANGE-ME-competition'      # carpeta del dataset oficial
OUT_DIR   = '/kaggle/working'
print(glob.glob('/kaggle/input/*'))"""),
    ("code", "# 2) Importar el código (lo busca en cualquier parte de /kaggle/input)\n" + FIND_CODE + """
try:
    import fitz  # noqa  (PyMuPDF, para leer PDFs)
except ImportError:
    import subprocess
    wheels = glob.glob('/kaggle/input/**/wheels/*.whl', recursive=True)
    if wheels:  # sin internet: instala desde la copia guardada por kaggle-save-models
        subprocess.run([sys.executable, '-m', 'pip', 'install', '-q', '--no-index',
                        '--find-links', os.path.dirname(wheels[0]), 'pymupdf'], check=True)
    else:
        subprocess.run([sys.executable, '-m', 'pip', 'install', '-q', 'pymupdf'], check=True)
from src.config import Config
from src.pipeline import run
from src.models import resolve"""),
    ("code", """# 3) Explorar los datos (mira el formato antes de configurar)
for f in sorted(glob.glob(COMP_DIR + '/**/*', recursive=True))[:40]:
    print(f, os.path.getsize(f) if os.path.isfile(f) else '')"""),
    ("code", """# 4) Configuración. La mejor en SciFact: 'best' = NLI DeBERTa-large (macro-F1 0.77, 0.5 s/afirmación)
#    'llm' = Qwen2.5-7B (0.74, 7 s) · 'fast' = NLI base (0.68) · 'cpu' = reglas (0.22, sin GPU)
PRESET = 'best'
if PRESET == 'llm':
    import subprocess
    subprocess.run([sys.executable, '-m', 'pip', 'install', '-q', '-U', 'bitsandbytes'], check=False)
cfg = Config.preset(PRESET).update({
    'verbose': False,
})
# ¿De dónde salen los modelos? '/kaggle/input/...' = copia local (funciona sin internet) · nombre = se descarga
for m in (cfg.dense_model, cfg.reranker_model, cfg.nli_model if cfg.verifier == 'nli' else cfg.llm_model):
    print(('local:    ' if resolve(m).startswith('/') else 'internet: ') + m, '->', resolve(m))"""),
    ("code", """# 5) Correr. Si los organizadores dan las afirmaciones, pasa claims_path; si dan respuestas de validación, gold_path.
PAPERS = COMP_DIR                 # o la subcarpeta con los PDFs/textos
CLAIMS = None                     # p.ej. COMP_DIR + '/test_claims.csv'
GOLD   = None                     # p.ej. un json de validación para medir
summary = run(PAPERS, OUT_DIR, CLAIMS, GOLD, cfg)"""),
    ("code", """# 6) Revisar resultados
import pandas as pd
sub = pd.read_csv(f'{OUT_DIR}/submission.csv')
print(sub.shape); sub.head(10)"""),
    ("code", """from IPython.display import Markdown
Markdown(open(f'{OUT_DIR}/report.md', encoding='utf-8').read()[:6000])"""),
]


def to_cell(kind, src):
    lines = src.splitlines(keepends=True)
    if kind == "md":
        return {"cell_type": "markdown", "metadata": {}, "source": lines}
    return {"cell_type": "code", "metadata": {}, "execution_count": None, "outputs": [], "source": lines}


SETUP_CODE = FIND_CODE + """
assert s, 'Falta prepare_scifact.py: vuelve a subir claim-tracer-src.zip (versión nueva)'
os.chdir('/kaggle/working')
import torch; print('GPU:', torch.cuda.is_available(), torch.cuda.get_device_name(0) if torch.cuda.is_available() else '')"""

scifact_cells = [
    ("md", """# Prueba del modo fuerte con SciFact
Mide los 3 niveles del sistema (Base / NLI / LLM) en SciFact (1,109 afirmaciones científicas reales con evidencia anotada),
para saber qué nivel funciona mejor.

Antes de correr, en el panel derecho:
- En *Session options*, Accelerator GPU T4 x2 e Internet encendido (requiere teléfono verificado).
- En *Add Input*, tu dataset `claim-tracer-src`.

Después dale a *Run All*. Tarda de 15 a 20 min."""),
    ("code", SETUP_CODE),
    ("code", """# Descargar SciFact y convertirlo al formato del pipeline
from prepare_scifact import main as prep
stats = prep(['--download', '--out', 'scifact'])"""),
    ("code", """# Muestra fija (misma para todos los niveles, comparación justa)
import random
from src.config import Config
from src.pipeline import run
claims = json.load(open('scifact/claims.json'))
random.Random(42).shuffle(claims)

def subset(n):
    path = f'scifact/claims_{n}.json'
    json.dump(claims[:n], open(path, 'w'))
    return path

RESULTS = {}
def bench(name, preset, overrides, n):
    cfg = Config.preset(preset).update({'verbose': False, **overrides})
    t = time.time()
    s = run('scifact/papers', f'out_{name}', subset(n), 'scifact/gold.json', cfg)
    m = s['metrics']
    RESULTS[name] = {'n': m['n'], 'recall@1': m['recall@1'], 'recall@3': m['recall@3'], 'mrr': m['mrr'],
                     'accuracy': m['labels']['accuracy'], 'macro_f1': m['labels']['macro_f1'],
                     'llm_fallbacks': s.get('llm_fallbacks', 0),
                     'seg/afirm': round((time.time() - t) / max(1, m['n']), 2)}
    print(name, RESULTS[name])"""),
    ("code", """# Confirmación con TODAS las afirmaciones (340). Solo modelos NLI: rápidos (~3 min cada uno).
N = len(claims)
bench('fast', 'fast', {}, N)
bench('best_k3', 'best', {'verify_k': 3}, N)
bench('best_k6', 'best', {}, N)                      # preset ganador tal cual
bench('best_k6_th0.5', 'best', {'nli_threshold': 0.5}, N)
bench('best_k6_th0.8', 'best', {'nli_threshold': 0.8}, N)"""),
    ("code", """# (Opcional, ~40 min) Juez LLM con todas las afirmaciones. Descomenta para correrlo.
# !pip install -q -U bitsandbytes
# bench('llm', 'llm', {}, N)"""),
    ("code", """# Resultado final + ganador
import pandas as pd
df = pd.DataFrame(RESULTS).T.sort_values('macro_f1', ascending=False)
print(df.to_string())
df.to_csv('scifact_benchmark.csv')
best = df.index[0]
print('\\nMejor configuración:', best, df.loc[best].to_dict())"""),
    ("code", """# Ver ejemplos del ganador
from IPython.display import Markdown
Markdown(open(f'out_{best}/report.md', encoding='utf-8').read()[:5000])"""),
]


OFFLINE_TEST = r'''
import csv, json, pathlib
from src.config import Config
from src.models import resolve
from src.pipeline import run

cfg = Config.preset('best').update({'verbose': False})
for m in (cfg.dense_model, cfg.reranker_model, cfg.nli_model):
    path = resolve(m)
    assert path.startswith('/kaggle/working/models'), f'{m} no se encontró localmente: {path}'
    print('local:', m, '->', path)

d = pathlib.Path('/tmp/offline_test'); (d / 'papers').mkdir(parents=True, exist_ok=True)
(d / 'papers' / 'p.txt').write_text(
    "Abstract\nIn 400 adults with hypertension, daily exercise reduced systolic blood pressure by 8 mmHg (p < 0.01).\n\n"
    "Methods\nParticipants were randomized to exercise or usual care for twelve weeks in three clinics.\n\n"
    "Results\nSystolic blood pressure decreased by 8 mmHg in the exercise group compared with the control group.\n")
json.dump([{"doc_id": "p", "claim_id": "c1", "claim": "Exercise lowers blood pressure in hypertensive adults."},
           {"doc_id": "p", "claim_id": "c2", "claim": "Exercise increased blood pressure in hypertensive adults."}],
          open(d / 'claims.json', 'w'))
run(str(d / 'papers'), str(d / 'out'), str(d / 'claims.json'), None, cfg)
for r in csv.DictReader(open(d / 'out' / 'submission.csv')):
    print(r['label'], '<-', r['claim'])
print('OFFLINE OK')
'''

save_models_cells = [
    ("md", """# Guardar los modelos para usarlos sin internet
Descarga los modelos del sistema y una copia de PyMuPDF, y prueba que todo funciona sin internet.

Se usa una sola vez:
1. En el panel derecho: Internet encendido, Accelerator GPU T4 x2 y, en *Add Input*, `claim-tracer-src`.
2. Arriba a la derecha: *Save Version > Save & Run All (Commit)*. Tarda unos 10 min.
3. Abre la versión guardada y busca `OFFLINE OK` al final del log.
4. En el notebook de la competencia: *Add Input > Your Work > Notebooks >* este notebook."""),
    ("code", "# 1) Código (se copia a /tmp para no duplicarlo en el output)\n"
             + FIND_CODE_TEMPLATE.replace("__DEST__", "/tmp/ct")),
    ("code", """# 2) Descargar modelos (solo pesos .safetensors, sin duplicados)
from huggingface_hub import list_repo_files, snapshot_download
from src.config import PRESETS, Config
best = Config.preset('best')
MODELS = [best.nli_model, best.dense_model, best.reranker_model,
          Config.preset('fast').nli_model]           # respaldo: NLI base (preset 'fast')
os.makedirs('/kaggle/working/models', exist_ok=True)
for name in MODELS:
    ignore = ['*.onnx', 'onnx/*', 'openvino/*', '*.h5', '*.msgpack', '*.ot', 'tf_model*', 'flax_model*', 'rust_model*']
    if any(f.endswith('.safetensors') for f in list_repo_files(name)):
        ignore.append('*.bin')
    dest = f"/kaggle/working/models/{name.replace('/', '__')}"
    snapshot_download(name, local_dir=dest, ignore_patterns=ignore)
    shutil.rmtree(f'{dest}/.cache', ignore_errors=True)
    mb = sum(f.stat().st_size for f in __import__('pathlib').Path(dest).rglob('*') if f.is_file()) / 1e6
    print(f'{name}: {mb:.0f} MB')"""),
    ("code", """# 3) Copia de PyMuPDF (para leer PDFs sin internet)
import subprocess
subprocess.run([sys.executable, '-m', 'pip', 'download', '-q', 'pymupdf', '--only-binary=:all:',
                '-d', '/kaggle/working/wheels'], check=True)
print(os.listdir('/kaggle/working/wheels'))"""),
    ("code", """# 4) Prueba SIN internet: corre el sistema con HF_HUB_OFFLINE=1 en un proceso aparte
import subprocess
env = {**os.environ, 'HF_HUB_OFFLINE': '1', 'TRANSFORMERS_OFFLINE': '1',
       'CLAIM_TRACER_MODEL_DIRS': '/kaggle/working/models', 'PYTHONPATH': '/tmp/ct'}
r = subprocess.run([sys.executable, '-c', OFFLINE_TEST_CODE], env=env, capture_output=True, text=True, cwd='/tmp')
print(r.stdout[-3000:]); print(r.stderr[-3000:])
assert r.returncode == 0 and 'OFFLINE OK' in r.stdout, 'La prueba offline falló: mira el error de arriba'
print('OFFLINE OK: ya puedes usar este notebook como input sin internet')"""),
]
# Cell 4 runs the test script; define it in its own cell just before.
save_models_cells.insert(4, ("code", "# Script de prueba offline\nOFFLINE_TEST_CODE = r'''" + OFFLINE_TEST + "'''"))


def write_nb(name, cell_list):
    nb = {
        "cells": [to_cell(k, s) for k, s in cell_list],
        "metadata": {"kernelspec": {"name": "python3", "display_name": "Python 3", "language": "python"},
                     "language_info": {"name": "python"}},
        "nbformat": 4, "nbformat_minor": 5,
    }
    out = ROOT / "notebooks" / name
    out.write_text(json.dumps(nb, indent=1, ensure_ascii=False), encoding="utf-8")
    print("wrote", out)


write_nb("kaggle_pipeline.ipynb", cells)
write_nb("kaggle_scifact_test.ipynb", scifact_cells)
write_nb("kaggle_save_models.ipynb", save_models_cells)
