# 🔬 Revisor IA que reproduce artículos científicos — AI Robotix Hackathon 2026

Para cada artículo de una colección, un agente lee el `paper.pdf`, su `README.md`, sus datos (`data/`) y sus suplementos (`supplements/`).
Luego **rehace el análisis paso a paso en Python** y compara sus números con los que reportaron los autores.
Cada afirmación queda marcada como **Verified / Contradicted / Impossible to assess**.
Después escribe un **dossier de revisión** donde cada hallazgo cita su fuente exacta: archivo + página, archivo + línea, o la corrida de análisis que lo produjo.
Al final escribe un resumen de toda la colección.

> El objetivo no es resumir papers, sino **reproducirlos** y mostrar el trabajo.

## Para los jueces (resumen de 1 minuto)
| | |
|---|---|
| API key | Se lee **solo** de la variable de entorno **`ANTHROPIC_API_KEY`** (en Kaggle: *Add-ons → Secrets* con ese nombre). No hay ninguna key en el código, el repo ni el Writeup. Si falta, el programa se detiene al arrancar, sin gastar |
| Modelo | **Claude Fable 5.2** (`claude-fable-5-2`), API de Anthropic, `effort=high`. Otro modelo: `--set claude_model=<id>` |
| Comando | `pip install -r requirements.txt` y luego `python -m src.review --collection <carpeta de los papers> --out outputs` |
| Tiempo y costo estimados **por paper** | **≈ $2.72 y ≈ 7 min** en promedio (rango $1.17–$4.78 y 2.6–15 min: sube con la cantidad de análisis que permiten los datos del paper). Tope duro: $5 por paper. El resumen de la colección suma ≈ $0.36 y 32 s. Medido en la corrida real de los 5 papers: $13.93 y ≈ 37 min en serie |
| Papers de cualquier campo | Mismo formato de carpeta (`paper.pdf`, `README.md`, `data/`, `supplements/`). Lee CSV/TSV, Excel, JSON y cualquier archivo de texto o código; datos de R, Parquet/Feather, Stata, SPSS, SAS, MATLAB, HDF5/netCDF, NumPy y archivos comprimidos. El código de los autores en R, MATLAB, Stata o Julia se lee y se re-implementa en Python. Los PDF escaneados se citan por página. El prompt no asume ningún campo |
| Precisión medida | En un benchmark a ciegas de 4 campos (psicología, economía, física y clima), encontró **5 de 5 errores sembrados** sin falsas alarmas en el paper de control. Costó $0.51–$0.87 por paper. Detalle en la sección de evaluación |
| Topes de gasto | Por defecto, el tope por corrida escala con la colección ($5 × papers + $1), así que una colección de cualquier tamaño se revisa completa. Para fijar un gasto total entre corridas: `--set budget_usd=20` |
| Más rápido | `--set parallel_papers=3` revisa 3 papers a la vez: mismo costo y menos tiempo total. La corrida medida fue en serie |
| Más barato | `--set claude_effort=medium`. Prueba A/B en Strittmatter 1993: **$0.89 y 106 s con `medium` frente a $1.26 y 158 s con `high`** (−29 % de costo, −33 % de tiempo). Hizo el mismo hallazgo central (el Z = 2.44 no se reproduce) y dio la misma decisión (Major revision), pero cubrió menos: 6 afirmaciones en vez de 7, 45 citas en vez de 73, y confianza Medium en vez de High. Por eso `high` queda por defecto |

## Cómo funciona

```
colección/NN_Autor_Año_*/ ──► collection.py   indexa paper.pdf (texto por página), data/, supplements/, README
                                   │
                                   ▼
                     ┌──── agente (agent.py) ─────────────────────────────┐
                     │  Claude Fable 5.2 (o Qwen2.5-7B local de respaldo)   │
                     │  herramientas (agent_tools.py), solo sobre SU carpeta:│
                     │   list_files · read_file · search · run_python        │
                     └──────────────────────────────────────────────────────┘
                                   │  JSON del dossier (esquema fijo)
                                   ▼
          dossier.py + citations.py   verificación DETERMINISTA de cada cita y degradación de veredictos sin evidencia
                                   │
                                   ▼
          decision.py                 recomendación con una RÚBRICA FIJA (igual para todos los papers)
                                   │
                                   ▼
     dossiers/<paper>.md|json · runs/<paper>/R1.py … · collection_summary.md · run_details.json
```

### 1. Cómo lee cada paper
- `paper.pdf` se envía **como PDF** a Claude, así el modelo ve también figuras y tablas tal como están impresas.
- En paralelo, `pdfplumber` extrae el texto **por página**, en el orden de lectura del propio PDF (correcto en revistas de 2 y 3 columnas y en escaneos OCR; si ese orden viene roto, reconstruye las columnas por geometría) y con secciones. Ese texto sirve para verificar las citas y para la búsqueda.
- `data/` y `supplements/` se inventarían con filas, columnas, hojas y páginas:
  - CSV, TSV, XLSX, XLS, PDF y DOCX;
  - cualquier archivo de texto o de código, sin importar la extensión (`.m`, `.do`, `.jl`, FASTA, `.dat`, `DESCRIPTION`…): se reconoce por su contenido y se cita por línea.
- Los formatos binarios se cargan en `run_python`, y la lista dice cómo abrir cada uno y, cuando se puede, su forma:
  - datos de R (`.rda`/`.rds`), que se leen sin R con `rdata`;
  - Parquet/Feather, Stata, SPSS, SAS, MATLAB, HDF5/netCDF y NumPy;
  - `.zip`/`.tar`/`.gz`, con la lista de su contenido.
- Si el PDF es un escaneo sin capa de texto, el agente lo lee en el PDF adjunto y cita la página. Esas citas se aceptan marcadas como "no comprobable".

### 2. Cómo verifica las afirmaciones contra datos, figuras y código
El agente sigue un bucle de uso de herramientas:
1. Elige las 4–8 afirmaciones principales, sobre todo las cuantitativas.
2. Busca dónde se reportan: texto, tablas, leyendas de figuras.
3. Escribe y ejecuta scripts con `run_python` sobre una **copia temporal** de la carpeta. Por ejemplo, recalcula conteos, medias, coeficientes de regresión, tamaños de efecto, estadísticos y p-valores, métricas de un modelo o magnitudes físicas. Si los autores compartieron código en R, MATLAB o Stata, lo lee y re-implementa el cálculo en Python. Una derivación la comprueba numéricamente con sympy, numpy o scipy.
4. Compara su resultado con lo reportado, dentro del redondeo publicado.

Cada ejecución queda guardada como `R1`, `R2`, … (código + salida) y se puede citar como evidencia.
Si los datos necesarios no están en la carpeta, la afirmación es **Impossible to assess** y el dossier dice qué falta. Nunca se inventa evidencia.

### 3. Cómo escribe el dossier
Al terminar de investigar, el modelo devuelve el dossier en JSON con un esquema fijo. El esquema va en el último mensaje y el código valida el JSON (ver la falla documentada: así la petición final tiene la misma forma que las anteriores y todo el historial se lee de la caché). El dossier contiene:
- resumen (≤150 palabras)
- afirmaciones numeradas
- veredicto por afirmación: Supported / Partially supported / Not supported / Cannot be assessed, más el estado de reproducción
- chequeo de datos y código (verificado / falló / no se pudo correr)
- *reporting gaps* (problemas documentados separados de información faltante)
- preguntas para los autores
- recomendación (Accept / Minor / Major revision / Reject) con nivel de confianza

### 4. Cómo decide la recomendación: rúbrica fija
Si el agente que investigó también eligiera el veredicto "a ojo", dos papers con problemas parecidos podrían recibir decisiones distintas. Por eso la recomendación sale de una **rúbrica fija** (`DECISION_CRITERIA` en `src/prompts.py`), igual para todos los papers:

| # | Criterio (se usa el PRIMERO que se cumple) | Decisión |
|---|---|---|
| 1 | La conclusión principal la contradicen los propios datos del paper o la reproducción | Reject |
| 2 | Un número central está contradicho más allá del redondeo | Major revision |
| 3 | El test detrás de un resultado central no está identificado o no reproduce el estadístico reportado | Major revision |
| 4 | El diseño o el análisis de un resultado central lo puede sesgar o inflar, y el paper no lo descarta | Major revision |
| 5 | Las afirmaciones centrales se reproducen y solo quedan detalles triviales | Accept |
| 6 | Lo central se sostiene; los problemas son de afirmaciones no centrales, redacción, etiquetas o detalles que se agregan sin análisis nuevo | Minor revision |

Cómo se aplica (`src/decision.py`):
1. Con el dossier ya terminado y verificado, una petición corta **sin herramientas** lee el dossier (no el paper). Nombra las afirmaciones centrales y el criterio que se cumple. Se le oculta la recomendación del agente investigador, para no anclarla.
2. **El código, no el modelo**, deriva la decisión del criterio elegido.
3. La confianza se limita según cuántas afirmaciones centrales se recalcularon de verdad (Verified/Contradicted): ninguna → Low, algunas → Medium, todas → High. La falta de datos baja la confianza, no empeora la decisión.
4. La recomendación original del agente se guarda al lado (`agent_recommendation`) y el dossier muestra las dos.

Cada petición tiene un tope de tokens (`decision_max_tokens`, 16 000 → máximo ≈ $0.65). En la corrida real costaron entre $0.09 y $0.16 cada una.
Un dossier de una corrida anterior sin esta decisión recibe solo el paso de decisión: la investigación no se repite ni se paga dos veces.

### 5. Trazabilidad: guardias deterministas (no dependen del modelo)
Cada cita es `{source, locator, quote}`, por ejemplo `paper.pdf · p.4 · "C statistic was 0.900"` o `R3 · "AUC = 0.901"`.
`citations.py` comprueba que el archivo, la página o las líneas, o la corrida existan, y que **la cita textual aparezca ahí**. La comparación normaliza espacios, guiones, ligaduras y signos.

| Guardia | Qué hace |
|---|---|
| Cita a un archivo, página o corrida inexistente, o cuyo texto no aparece en la fuente | Se descarta y se lista en el apéndice B |
| Número con el decimal corrido (1.25 vs 12.5) | No cuenta como coincidencia: los puntos decimales se conservan al comparar |
| Página o línea equivocada pero la cita existe | Se corrige y se anota la corrección |
| Cita a la corrida R*n* equivocada, pero el texto lo imprimió otra corrida | Se mueve a la corrida correcta y se anota |
| Cita a una página escaneada (PDF sin capa de texto en la mayoría de sus páginas) | Se acepta la página, marcada como "cita no comprobable". En un PDF normal, una página de figura sin texto se sigue comprobando |
| Veredicto sin ninguna cita válida | Se degrada a **Cannot be assessed** |
| "Verified"/"Contradicted" sin una corrida o archivo de datos citado | Pasa a **Impossible to assess** |
| Afirmación sin evaluar | Se agrega como **Cannot be assessed**, no se oculta |
| Estadístico reportado con su p-valor: t, F, χ², r, z en estilo APA, y OR/RR/HR con IC 95 % | `src/statcheck.py` recalcula el p desde el estadístico y sus grados de libertad, permitiendo el redondeo de ambos (la idea de *statcheck*, Nuijten et al. 2016). En razones, el IC y el p deben coincidir en significancia. Funciona en papers de cualquier campo y **sin datos**. Antes de investigar, el agente recibe la lista de los que no cuadran, con página y cita textual, y debe comprobarlos con `run_python`: puede ser un test de una cola, una corrección múltiple o una errata. El resultado queda en el apéndice B del dossier |

### 6. Resumen de la colección
`collection_summary.py` detecta solapamientos de forma automática:
- archivos idénticos (hash);
- accesiones y repositorios compartidos: GEO, dbGaP, SRA, Zenodo, Dryad, figshare, Dataverse, ICPSR, OSF, PDB…;
- nombres de cohortes y datasets conocidos de varios campos: Framingham, UK Biobank, PSID, ImageNet, ERA5, SDSS…

Los nombres se comparan como palabras completas, así que "cocoa" no cuenta como "COCO".
Con eso y los dossiers, el modelo escribe: hallazgos en conflicto, estudios que comparten datos y qué evidencia adicional hace falta.

## Reglas que respeta
- **Solo la colección como evidencia:** no hay búsqueda web ni recuperación externa. Las herramientas solo leen la carpeta del paper.
- **Código del modelo aislado:** `run_python` corre en otro proceso, sobre una copia temporal, con límite de tiempo y **sin variables de entorno secretas** (la API key no llega al código generado).
  Además, `src/sandbox_guard.py` instala un *audit hook* de Python que **bloquea la red** (la búsqueda web queda imposible, no solo prohibida en el prompt), **bloquea lanzar otros programas** y **bloquea leer archivos de la carpeta del usuario** fuera de la copia de trabajo. Hay tests que lo comprueban.
  Es un guardia de política, no un sandbox a nivel de sistema operativo; en Kaggle todo corre además dentro de un contenedor desechable.
- **Sin credenciales en el repo:** la key va en una variable de entorno o en *Kaggle Secrets*.
- **Datos de la competencia fuera del repo:** `.gitignore` excluye PDFs, la colección y las salidas de los papers de la competencia (citan los papers). Sí se publican `outputs/run_details.json`, `outputs/ab_medium/run_details.json` (modelos, tokens, costo y tiempo, sin texto de los papers) y la salida completa del benchmark sintético en `outputs/benchmark/`.
- La salida juzgada no se edita a mano.

## Instalación y uso

### En tu PC (Windows / Linux / Mac, sin GPU)
```powershell
pip install -r requirements.txt
$env:ANTHROPIC_API_KEY = "<tu key>"          # Linux/Mac: export ANTHROPIC_API_KEY=...
python -m src.review --collection ruta\AI_Robotix_Hackathon_Papers --out outputs
```
Opciones útiles:
```powershell
python -m src.review --collection ... --papers 01                 # solo un paper (prueba barata)
python -m src.review --collection ... --set claude_effort=medium   # más barato y rápido (medido abajo)
python -m src.review --collection ... --set dossier_language=Spanish
python -m src.review --collection ... --llm local                  # modelo local gratis (necesita GPU)
python -m src.review --collection ... --set parallel_papers=3      # 3 papers a la vez: mismo costo, menos tiempo
python -m src.review --collection ... --set budget_usd=20          # gasto máximo sumando todas las corridas
```

### En Kaggle
1. Sube `kaggle_upload/claim-tracer-src.zip` como Dataset `claim-tracer-src`. Se genera con `python scripts/build_review_notebook.py`.
2. Importa `notebooks/kaggle_review.ipynb`.
3. En *Add Input*, agrega la colección y `claim-tracer-src`. En *Add-ons → Secrets*, agrega `ANTHROPIC_API_KEY`. Activa Internet ON (solo para llegar a la API).
4. Haz *Run All*. Los resultados quedan en `/kaggle/working/outputs/` y en `outputs.zip`.

### Probar sin API key
```powershell
python scripts/make_sample_collection.py      # colección sintética de 2 papers (incluye una inconsistencia plantada)
python -m pytest -q -p no:anyio               # 77 tests; el bucle de Claude y la rúbrica se prueban con un cliente falso
```

## Evaluación con errores sembrados (benchmark de 4 campos)
Los 5 papers de la competencia no traen respuestas correctas, así que no dicen cuántos errores **se le escapan** al sistema. Para medirlo, `scripts/make_benchmark.py` genera 4 papers sintéticos de 4 campos, con datos simulados en formatos que no aparecen en la colección. Tres llevan errores sembrados a propósito y uno es un control sin errores:

| Paper | Campo | Datos y código | Errores sembrados | Decisión esperada |
|---|---|---|---|---|
| 01 Rivera 2024 | Psicología | SPSS `.sav` | p = .021 con t(58) = 1.60 (el p real es .115) · una media imposible para n = 30 en escala entera (GRIM) | Reject o Major |
| 02 Okafor 2023 | Economía | Parquet + código Stata `.do` | el resumen dice 1.51, el doble del β = −0.75 de la Tabla 2 | Major |
| 03 Lindqvist 2022 | Física | MATLAB `.mat` + `.m` | una constante de resorte con dígitos traspuestos (521.8 vs 512.8) · un R² declarado > 0.999 que los datos dan 0.987 | Major |
| 04 Tanaka 2021 | Clima | `.zip` de CSV por estación | ninguno (control: mide falsas alarmas) | Accept o Minor |

Los papers no dicen que son de prueba, y la clave de respuestas (`data/benchmark_key.json`) queda fuera de la carpeta que lee el agente. `scripts/score_benchmark.py` cuenta un error como encontrado si su número aparece en algo que el dossier **marca como problema**: un veredicto Contradicted, Not supported o Partially supported, un problema documentado o un chequeo de datos fallido. Lo que se marca sin corresponder a un error sembrado se lista aparte para leerlo a mano, porque puede ser una falsa alarma o un hallazgo real.
```powershell
python scripts/make_benchmark.py                                             # gratis, determinista
python -m src.review --collection data\benchmark --out outputs\benchmark --set budget_usd=4 max_cost_per_paper=1.5
python scripts/score_benchmark.py --out outputs/benchmark                    # -> outputs/benchmark/benchmark_score.md
```
**Resultado (corrida del 2026-12-07, Claude Fable 5.2, `effort=high`): 5 de 5 errores sembrados encontrados, 4 de 4 decisiones como se esperaban, y el control salió *Accept* (High).** Costó $2.91 y 8.5 min en total, entre $0.51 y $0.87 por paper (88–153 s).

| Paper | Errores encontrados | Otras marcas | Decisión | Costo | Tiempo |
|---|---|---|---|---|---|
| Rivera (psicología) | 2 / 2 | 5 | Reject | $0.87 | 153 s |
| Okafor (economía) | 1 / 1 | 3 | Major revision | $0.71 | 125 s |
| Lindqvist (física) | 2 / 2 | 4 | Reject | $0.69 | 112 s |
| Tanaka (clima, control) | sin errores | 1 | Accept (High) | $0.51 | 88 s |

- **Las "otras marcas" se leyeron una por una y ninguna es falsa.** Unas son consecuencia de los errores sembrados: si el p real es .115, la conclusión de Rivera cae; si el resorte C no es lineal, no sirve como sensor lineal. Otras son rarezas reales de nuestros datos simulados, que no habíamos visto: un participante de 16 años en una muestra de universitarios, una variable de población que salta de un año a otro y extensiones guardadas con más decimales que la resolución del instrumento. Las demás son verdades sobre el texto: Okafor tiene una "Tabla 2" sin Tabla 1.
- **La única marca en el control también es cierta:** el texto del paper dice que el paquete trae código de análisis, y no lo trae. Es un defecto de nuestro generador, que repite esa frase en todos los papers. No es una falsa alarma.
- **Una corrección a la clave, a la vista:** la clave decía *Major revision* para Lindqvist, y el sistema dio *Reject*. La conclusión principal de ese paper es justamente "los tres resortes cumplen la ley de Hooke", y el resorte C no la cumple, así que el criterio 1 de la rúbrica (Reject) también es correcto. Ampliamos la clave a "Reject o Major" después de la corrida. Con la clave original habrían sido 3 de 4 decisiones.
- El error de p-valor de Rivera también lo marcó el chequeo estadístico determinista antes de que el agente empezara.

## Salidas
| Archivo | Contenido |
|---|---|
| `dossiers/<paper>.md` | Dossier legible: secciones 1–7, apéndice A con cada análisis (código + salida), B con las guardias aplicadas y C con los detalles de ejecución |
| `dossiers/<paper>.json` | Lo mismo en JSON, con cada cita verificada (`valid`, `quote_verified`, `location`) y el log de llamadas a herramientas |
| `runs/<paper>/R<n>.py`, `.txt` | Cada script que corrió el agente y su salida completa |
| `collection_summary.md`, `.json` | Tabla por paper, conflictos, datos compartidos, evidencia faltante |
| `run_details.json` | Modelos, versiones, tokens, costo y tiempo por paper y total |

## Detalles de ejecución (run details)
Resumen para jueces, con la tabla de resultados por paper: [`docs/kaggle_writeup.md`](docs/kaggle_writeup.md).

| | |
|---|---|
| Modelo principal | **Claude Fable 5.2** (`claude-fable-5-2`), API de Anthropic: el modelo más capaz abierto a todos los clientes. Alternativa a mitad de precio con el mismo código: `--set claude_model=claude-opus-5-5`. *Adaptive thinking*, `effort=high`, respuestas en streaming, *prompt caching*, *structured outputs* para la decisión con rúbrica y el resumen de la colección |
| Respaldo si el modelo rechaza una petición | *Server-side fallback* de Anthropic (`fallbacks: "default"`, beta `server-side-fallback-2026-07-01`) |
| Modelo local alternativo | `Qwen/Qwen2.5-7B-Instruct` (Apache-2.0), 4-bit, en GPU T4. Sin costo ni key, menor calidad |
| Proveedor de API externo | Solo Anthropic. Sin búsqueda web |
| Dependencias | ver `requirements.txt`; las versiones exactas de cada corrida quedan en `run_details.json` |
| Precio Fable 5.2 | $8 / M tokens de entrada, $40 / M de salida, $0.20 / M de lectura de caché |
| Control de gasto | Tope duro por paper (`max_cost_per_paper`, $5): al llegar, deja de investigar y escribe el dossier. Tope por corrida (`max_cost_total`; por defecto $5 × papers + $1, así ninguna colección queda a medias): al llegar, no empieza papers nuevos. Reanudación (`resume`): un paper ya revisado con el mismo modelo y sin error se reutiliza, no se paga dos veces. Presupuesto entre corridas (`budget_usd`; opcional, por ejemplo `--set budget_usd=20`, que es como se hicieron nuestras corridas): cada paso pagado se anota en `outputs/spend_ledger.jsonl` y un paper solo empieza si su tope aún cabe en lo que queda. Si un paper termina con error, la corrida se detiene (`stop_after_failed_paper`) para no pagar el mismo fallo en los demás. La respuesta del modelo se guarda (`<paper>.raw.json`) antes de procesarla. La decisión con rúbrica tiene su propio tope de tokens (`decision_max_tokens`) y solo corre si quedan al menos $0.50 del presupuesto |
| Tiempo y costo por colección (5 papers) | **≈ $13.93 y ≈ 37 min** (corrida real del 2026-12-07, papers en serie, Python 3.14.3, `anthropic` 2.17.0). Por paper (investigación + decisión con rúbrica): 01 $2.16 + $0.10 / 278 s + 11 s · 02 $2.46 + $0.12 / 349 s + 14 s · 03 $1.07 + $0.09 / 145 s + 12 s · 04 $2.65 + $0.13 / 381 s + 14 s · 05 $4.62 + $0.16 / 890 s + 20 s; resumen de la colección $0.36 / 32 s; carga inicial de la colección ≈ 1 min. Total: 52 llamadas a la API, 190 k tokens de salida, 3.34 M leídos de caché. Resultado: 5 dossiers sin error, 488 citas verificadas contra el texto (100 % de las que quedaron; 2 descartadas), 32 análisis ejecutados (2 fallaron por errores del propio código del modelo y él mismo los corrigió en el siguiente intento), recomendaciones: 2 Minor revision y 3 Major revision, cada una con su criterio de la rúbrica. La decisión con rúbrica se agregó después de la primera corrida y se aplicó a esos mismos dossiers sin repetir la investigación. Las cifras exactas quedan en `run_details.json` |

## Una falla documentada
**El sistema recomendó "Minor revision" para los 5 papers, aunque su propia evidencia pedía más en 3 de ellos.**

- **Qué pasó:** en la corrida real (2026-12-07), el agente investigador terminó cada dossier con *Minor revision (Medium)*, los cinco iguales. Pero sus propios análisis decían otra cosa:
  - En Strittmatter 1993, su corrida R1 muestra que el Z = 2.44 reportado no sale con ninguna fórmula estándar (3.43–5.33 con los mismos datos) y el paper no describe el test.
  - En Cohen 2018, documentó que los controles son mucho más jóvenes que los casos (37.2 % vs 3.5 % menores de 40) y que la edad sola ya da AUC 0.689.

  Aun así, llamó a todo eso "problemas de reporte que se pueden corregir sin cambiar las conclusiones".
- **Por qué:** la recomendación era un juicio global, sin criterios escritos. El agente se ancló en "la dirección del hallazgo principal se sostiene", y eso era cierto en los cinco papers. La decisión no seguía la evidencia que el mismo agente acababa de producir, y sin reglas escritas tampoco se podía auditar por qué un paper recibía una decisión y no otra.
- **Corrección:** la rúbrica fija de la sección 4 (`src/decision.py`).
  - Una petición aparte, sin herramientas, elige el primer criterio que se cumple. El código deriva la decisión de ese criterio.
  - Esa petición no ve la recomendación original, para no anclarse en ella.
  - La confianza queda limitada por cuántas afirmaciones centrales se recalcularon.
  - Se aplicó a los mismos 5 dossiers sin repetir la investigación ($0.60 en total).
- **Resultado:** 3 de 5 pasaron a *Major revision*, cada uno con su criterio:

  | Paper | Agente | Rúbrica | Criterio |
  |---|---|---|---|
  | Meigs 2008 | Minor | Minor (Medium) | 6: el 17.7 vs 18.0 es un desajuste texto-tabla en una afirmación no central |
  | Cohen 2018 | Minor | **Major** (High) | 4: controles más jóvenes; la especificidad puede estar inflada |
  | Strittmatter 1993 | Minor | **Major** (High) | 3: el test del resultado central no está identificado y no reproduce el Z |
  | Parsons 2008 | Minor | **Major** (Medium) | 4: la supervivencia por IDH1 no está ajustada por edad (~20 años de diferencia) |
  | Mathys 2019 | Minor | Minor (High) | 6: lo central se reproduce desde las tablas suplementarias |

  La recomendación original sigue en cada `dossiers/<paper>.json` (`agent_recommendation`) y en la sección 7 del dossier, así que el cambio se puede auditar.
- **Límite que queda:** elegir qué afirmaciones son "centrales" y si un diseño "puede sesgar" sigue siendo un juicio del modelo. En Mathys 2019 la corrección múltiple se describe como FDR pero se comporta como Holm. La decisión lo trató como un error de etiqueta (Minor) y anotó que una lectura más estricta lo pondría en el criterio 3 (Major).
- **Tests:** `test_rubric_decision_comes_from_the_criterion_and_confidence_from_the_evidence`, `test_rubric_decision_with_no_valid_criterion_keeps_the_agents_recommendation`, `test_reused_dossier_gets_the_rubric_decision_without_a_new_investigation`, `test_decision_only_step_respects_the_budget`.

**Errores de cita que el sistema atrapa y corrige solo.** El verificador encontró 3 citas cuyo texto no estaba donde el modelo dijo:
- en Parsons 2008, una fila `BR28P 0 0 1` citada como salida de R2 que en realidad imprimió R1. Ahora el verificador la mueve a la corrida correcta, igual que ya hacía con páginas y líneas equivocadas, y la cita queda válida;
- en Mathys 2019, dos etiquetas `2 2` dibujadas dentro de una figura. No existen en el texto del PDF y no se pueden comprobar, así que se descartan. Desde ahora el prompt pide citar en esos casos la leyenda de la figura.

**Los dossiers ya pagados se re-verifican gratis.** Al reutilizar un dossier, el sistema vuelve a aplicar las guardias actuales sobre la respuesta guardada del modelo (`<paper>.raw.json`) y las corridas guardadas, sin ninguna petición a la API (`_reverify_reused` en `src/review.py`). Así la corrección de arriba llegó al dossier de Parsons: 106 → 107 citas válidas, mismos veredictos y misma decisión. Los otros 4 dossiers salieron idénticos.

### Otra falla, de infraestructura
**Primera corrida real (paper 01, Meigs 2008, Claude Fable 5.2): $2.25 de investigación perdidos en el último paso.**

- **Qué pasó:** el agente investigó 296 s (ejecuciones R1–R3 y más: totales de la Figura 1B, tablas de reclasificación, odds ratios por variante). Al pedir el dossier final con *structured outputs* (`output_config.format` con el esquema JSON), la API respondió `400 The compiled grammar is too large ... Simplify your tool schemas or reduce the number of strict tools`. El paper quedó con `error` y sin dossier.
- **Causa:** el esquema copiaba el objeto "cita" 8 veces y la petición llevaba además las 4 herramientas; el compilador de gramática de la API lo rechazó por tamaño. Había un segundo problema escondido: cambiar el formato de salida a mitad de la conversación invalida la caché, así que aun funcionando esa última llamada habría pagado todo el historial a precio completo.
- **Corrección:** (1) el esquema define la cita una sola vez (`$defs`/`$ref`); (2) el dossier final se pide con el esquema dentro del mensaje y se valida en código, con la misma forma de petición que el resto del bucle (caché intacta); (3) si una petición con esquema recibe ese 400 (que no se cobra), el agente repite la petición con el esquema en texto y conserva todo el trabajo; (4) si ningún paper sale bien, no se paga el resumen de la colección. Tests: `test_grammar_too_large_falls_back_to_schema_in_text`, `test_claude_agent_loop_with_fake_client`.

### Registro completo de fallas
Todas las fallas que tuvo el sistema en corridas reales, con su estado. Cada estado se puede comprobar con los tests, con los `run_details.json` publicados y, al correr el sistema, con `outputs/`.

| # | Falla | Costo | Causa | Corrección | Estado |
|---|---|---|---|---|---|
| 1 | La petición final fue rechazada con un `400 compiled grammar is too large` (paper 01, primera corrida) | $2.25 | Esquema del dossier demasiado grande junto a las herramientas | Cita definida una vez, esquema en el mensaje validado en código, reintento automático si vuelve el 400 | **Corregida y verificada.** La corrida completa siguiente terminó los 5 papers sin error. Test: `test_grammar_too_large_falls_back_to_schema_in_text` |
| 2 | Un paper falló al instante con `401 Invalid bearer token`, y aun así se intentó el resumen de la colección | $0 | `ANTHROPIC_API_KEY` no estaba puesta en esa terminal y el SDK usó otro token que había en el entorno (el de otra aplicación) | Se usa solo `ANTHROPIC_API_KEY`, pasada explícitamente; si falta, el programa se detiene al arrancar. Un 401/403 o falta de crédito detiene toda la corrida. Sin papers buenos no se paga el resumen | **Corregida y verificada.** Las corridas siguientes autenticaron bien. Tests: `test_bad_credentials_stop_the_whole_run`, `test_a_failed_paper_stops_the_run_and_every_cent_is_in_the_ledger` |
| 3 | Recomendación *Minor revision* para los 5 papers, en contra de la propia evidencia (falla documentada principal, arriba) | — | Juicio global sin criterios escritos | Rúbrica fija, decisión derivada en código, confianza limitada por la evidencia | **Corregida y verificada** en la corrida de decisión ($0.60): 3 de 5 pasaron a Major. Sigue abierto un límite: decidir qué es "central" lo juzga el modelo |
| 4 | 2 de 32 análisis del modelo fallaron por errores en su propio código: R5 de Mathys (`TypeError` de formato de texto) y R11 de Mathys (`applymap`, eliminado en pandas 3) | incluido | Errores de programación del modelo; el de `applymap`, por usar una API que ya no existe en la versión instalada | El agente lee el error y repite: R6 y R12 corrieron bien. **Prevención:** `run_python` ahora le dice al modelo las versiones instaladas (pandas 3.0.2, numpy 2.4.4, …) y que `applymap` ya no existe | **Corregida.** En la corrida, por el propio agente. El error de versión, prevenido en el código (test: `test_run_python_tells_the_model_the_installed_library_versions`). Un error de programación común, como el `TypeError`, puede volver a pasar: es normal y el agente lo corrige solo |
| 5 | 3 citas cuyo texto no estaba donde el modelo dijo: una fila en Parsons (R2) y dos etiquetas de figura en Mathys | — | Parsons: el modelo citó la corrida equivocada. Mathys: citó texto dibujado dentro de una figura | El verificador mueve una cita a la corrida que de verdad imprimió el texto. El prompt pide citar la leyenda cuando el valor está dentro de una figura. Los dossiers guardados se re-verifican gratis | **Corregida.** Parsons quedó con 107/107 citas válidas (tests: `test_quote_cited_to_the_wrong_run_is_moved_to_the_run_that_printed_it`, `test_reused_dossier_is_re_verified_with_the_current_guards_for_free`). Las 2 citas de Mathys siguen descartadas en ese dossier, porque texto dentro de una imagen no se puede comprobar; la regla nueva aplica a las corridas nuevas (test: `test_prompt_says_how_to_cite_a_value_read_from_a_figure`). Ninguna cita falsa llega nunca a un dossier |

## Estructura del código
| Archivo | Rol |
|---|---|
| `src/collection.py` | Carga carpetas, indexa páginas, archivos y pasajes |
| `src/agent_tools.py` | `list_files`, `read_file`, `search`, `run_python` (sandbox) |
| `src/sandbox_guard.py` | Audit hook del código generado: sin red, sin otros programas, sin archivos del usuario |
| `src/agent.py` | Bucle del agente: Claude (SDK oficial `anthropic`), local (Qwen) y mock (tests) |
| `src/prompts.py` | Todos los prompts y esquemas JSON, en un solo lugar para divulgarlos |
| `src/citations.py` | Verificador de citas |
| `src/statcheck.py` | Recalcula el p-valor de cada estadístico reportado en el paper (cualquier campo, sin datos) |
| `scripts/make_benchmark.py`, `score_benchmark.py` | Benchmark de 4 campos con errores sembrados y su puntuación |
| `src/dossier.py` | Guardias y render Markdown |
| `src/decision.py` | Recomendación con la rúbrica fija: decisión derivada del criterio, confianza limitada por la evidencia |
| `src/collection_summary.py` | Solapamientos y resumen de la colección |
| `src/review.py` | CLI y orquestación; escribe `run_details.json` |
| `src/usage.py` | Tokens y costo |
| `src/pipeline.py`, `verify.py`, `retrieve.py` | Primera versión: rastreador afirmación→evidencia (BM25 + NLI). Lo usa la herramienta `search` |

### Experimento previo (SciFact)
Antes de conocer el formato final se midió un rastreador afirmación→evidencia sobre las 340 afirmaciones de SciFact dev.
El mejor resultado fue NLI DeBERTa-v3-large con BM25 + embeddings + reranker: **macro-F1 0.78**, recall@3 0.87.
Ese buscador BM25 es el que usa hoy la herramienta `search` del agente.
Detalles en `notebooks/kaggle_scifact_test.ipynb` y `src/pipeline.py`.

## Licencias
El código usa solo dependencias con licencias OSI que permiten uso comercial: anthropic (MIT), pdfplumber (MIT), pandas, numpy, scipy, scikit-learn, statsmodels y sympy (BSD), openpyxl y rdata (MIT), xlrd y h5py (BSD), pyarrow y pyreadstat (Apache-2.0), y Qwen2.5-7B-Instruct (Apache-2.0).
PyMuPDF (AGPL) es opcional y solo se usa si pdfplumber no está instalado.
