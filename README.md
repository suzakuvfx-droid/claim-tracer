# Claim Tracer

Revisor automático de artículos científicos, hecho para el AI Robotix Hackathon 2026.

Le das una colección de papers y, para cada uno, un agente lee el `paper.pdf`, el `README.md`, los datos (`data/`) y los suplementos (`supplements/`). Después rehace los análisis en Python y compara sus números con los que publicaron los autores. Cada afirmación termina marcada como Verified, Contradicted o Impossible to assess.

Por cada paper sale un dossier de revisión en el que cada hallazgo dice de dónde viene: archivo y página, archivo y línea, o el análisis que lo produjo. Al final se escribe un resumen de toda la colección.

No opina sobre el paper: intenta reproducirlo y deja el trabajo a la vista.

## Resumen rápido

| | |
|---|---|
| API key | Solo se lee de la variable de entorno `ANTHROPIC_API_KEY` (en Kaggle, en *Add-ons > Secrets* con ese mismo nombre). No hay ninguna key en el código, en el repo ni en el Writeup. Si falta, el programa se detiene al arrancar y no gasta nada. La excepción es una máquina con GPU y `torch` (como Kaggle): ahí usa el modelo local gratis y lo avisa |
| Modelo | Claude Fable 5.2 (`claude-fable-5-2`) por la API de Anthropic, con `effort=high`. Para usar otro: `--set claude_model=<id>` |
| Comando | `pip install -r requirements.txt` y después `python -m src.review --collection <carpeta de los papers> --out outputs` |
| Tiempo y costo por paper | Unos $2.72 y 7 min de promedio. Va de $1.17 a $4.78 y de 2.6 a 15 min, según cuántos análisis permitan los datos del paper. El tope es de $5 por paper. El resumen de la colección suma unos $0.36 y 32 s. La corrida real de los 5 papers, uno detrás de otro, costó $13.93 y tardó unos 37 min |
| Papers de cualquier campo | Las carpetas tienen el mismo formato (`paper.pdf`, `README.md`, `data/`, `supplements/`). Lee CSV/TSV, Excel, JSON y cualquier archivo de texto o código, además de datos de R, Parquet/Feather, Stata, SPSS, SAS, MATLAB, HDF5/netCDF, NumPy y archivos comprimidos. Si los autores escribieron su código en R, MATLAB, Stata o Julia, el agente lo lee y lo vuelve a escribir en Python. Los PDF escaneados se citan por página. El prompt no da por hecho ningún campo |
| Precisión medida | En un benchmark a ciegas con papers de psicología, economía, física y clima encontró los 5 errores sembrados y no dio falsas alarmas en el paper de control. Costó entre $0.51 y $0.87 por paper. El detalle está más abajo, en la sección de evaluación |
| Topes de gasto | El tope por corrida crece con la colección ($5 por paper más $1), así que una colección de cualquier tamaño se revisa entera. Para fijar un gasto total entre varias corridas: `--set budget_usd=20` |
| Más rápido | `--set parallel_papers=3` revisa 3 papers a la vez. Cuesta lo mismo y tarda menos en total. La corrida que medimos fue en serie |
| Más barato | `--set claude_effort=medium`. Lo probamos en Strittmatter 1993: $0.89 y 106 s con `medium` contra $1.26 y 158 s con `high`, un 29 % menos de costo y un 33 % menos de tiempo. Encontró lo mismo (el Z = 2.44 no se reproduce) y dio la misma decisión (Major revision), pero revisó menos: 6 afirmaciones en vez de 7, 45 citas en vez de 73 y confianza Medium en vez de High. Por eso dejamos `high` por defecto |

## Cómo funciona

```
colección/NN_Autor_Año_*/ ──► collection.py   indexa paper.pdf (texto por página), data/, supplements/, README
                                   │
                                   ▼
                     ┌──── agente (agent.py) ─────────────────────────────┐
                     │  Claude Fable 5.2 (o Qwen2.5-7B local de respaldo)   │
                     │  herramientas (agent_tools.py), solo sobre su carpeta:│
                     │   list_files · read_file · search · run_python        │
                     └──────────────────────────────────────────────────────┘
                                   │  JSON del dossier (esquema fijo)
                                   ▼
          dossier.py + citations.py   verificación determinista de cada cita; veredictos sin evidencia se degradan
                                   │
                                   ▼
          decision.py                 recomendación con una rúbrica fija (la misma para todos los papers)
                                   │
                                   ▼
     dossiers/<paper>.md|json · runs/<paper>/R1.py … · collection_summary.md · run_details.json
```

### 1. Cómo lee cada paper
- `paper.pdf` se le manda a Claude como PDF, así el modelo ve las figuras y las tablas tal como salen impresas.
- Aparte, `pdfplumber` saca el texto página por página, en el orden de lectura del propio PDF. Ese orden funciona en revistas de 2 y 3 columnas y en escaneos con OCR; si viene roto, las columnas se reconstruyen por geometría. Con ese texto se verifican las citas y funciona la búsqueda.
- De `data/` y `supplements/` se arma un inventario con filas, columnas, hojas y páginas:
  - CSV, TSV, XLSX, XLS, PDF y DOCX;
  - cualquier archivo de texto o de código, tenga la extensión que tenga (`.m`, `.do`, `.jl`, FASTA, `.dat`, `DESCRIPTION`...). Se reconoce por el contenido y se cita por línea.
- Los formatos binarios se abren dentro de `run_python`. La lista de archivos le dice al agente cómo abrir cada uno y, cuando se puede, qué forma tiene:
  - datos de R (`.rda`/`.rds`), que se leen con `rdata` sin tener R instalado;
  - Parquet/Feather, Stata, SPSS, SAS, MATLAB, HDF5/netCDF y NumPy;
  - `.zip`/`.tar`/`.gz`, con la lista de lo que traen.
- Si el PDF es un escaneo sin capa de texto, el agente lo lee en el PDF adjunto y cita la página. Esas citas se aceptan, marcadas como "no comprobable".

### 2. Cómo comprueba las afirmaciones
El agente trabaja en un bucle con herramientas:
1. Elige entre 4 y 8 afirmaciones principales, sobre todo las que tienen números.
2. Busca dónde aparecen: en el texto, en las tablas o en las leyendas de las figuras.
3. Escribe scripts y los corre con `run_python` sobre una copia temporal de la carpeta. Así recalcula conteos, medias, coeficientes de regresión, tamaños de efecto, estadísticos y p-valores, métricas de un modelo o magnitudes físicas. Si los autores compartieron código en R, MATLAB o Stata, lo lee y rehace el cálculo en Python. Las derivaciones las comprueba numéricamente con sympy, numpy o scipy.
4. Compara su resultado con lo publicado, dentro del redondeo que usaron los autores.

Cada ejecución se guarda como `R1`, `R2`, ... (código y salida) y se puede citar como evidencia. Si los datos que hacen falta no están en la carpeta, la afirmación queda como Impossible to assess y el dossier dice qué falta. El sistema no inventa evidencia.

### 3. Cómo escribe el dossier
Cuando termina de investigar, el modelo devuelve el dossier en JSON con un esquema fijo. El esquema va en el último mensaje y el código valida el JSON; así la petición final tiene la misma forma que las anteriores y todo el historial se lee de la caché (la falla de infraestructura de más abajo explica por qué importa). El dossier tiene:
- un resumen de hasta 150 palabras;
- las afirmaciones numeradas;
- un veredicto por afirmación (Supported, Partially supported, Not supported o Cannot be assessed) y su estado de reproducción;
- el chequeo de datos y código: verificado, falló o no se pudo correr;
- los *reporting gaps*, con los problemas documentados separados de la información que falta;
- preguntas para los autores;
- una recomendación (Accept, Minor revision, Major revision o Reject) con su nivel de confianza.

### 4. Cómo decide la recomendación
Si el mismo agente que investigó eligiera el veredicto a ojo, dos papers con problemas parecidos podrían salir con decisiones distintas. Por eso la recomendación sale de una rúbrica fija (`DECISION_CRITERIA` en `src/prompts.py`), la misma para todos los papers:

| # | Criterio (cuenta el primero que se cumple) | Decisión |
|---|---|---|
| 1 | Los propios datos del paper o la reproducción contradicen la conclusión principal | Reject |
| 2 | Un número central está contradicho más allá del redondeo | Major revision |
| 3 | El test detrás de un resultado central no está identificado o no reproduce el estadístico reportado | Major revision |
| 4 | El diseño o el análisis de un resultado central lo puede sesgar o inflar, y el paper no lo descarta | Major revision |
| 5 | Las afirmaciones centrales se reproducen y solo quedan detalles triviales | Accept |
| 6 | Lo central se sostiene; los problemas están en afirmaciones no centrales, en la redacción, en etiquetas o en detalles que se agregan sin análisis nuevo | Minor revision |

Así se aplica (`src/decision.py`):
1. Con el dossier ya terminado y verificado, una petición corta y sin herramientas lee el dossier (no el paper), nombra las afirmaciones centrales y dice qué criterio se cumple. No ve la recomendación del agente que investigó, para que no se ancle en ella.
2. El código deriva la decisión a partir del criterio elegido.
3. La confianza depende de cuántas afirmaciones centrales se recalcularon de verdad (Verified o Contradicted): Low si ninguna, Medium si algunas, High si todas. Que falten datos baja la confianza, pero no empeora la decisión.
4. La recomendación original del agente se guarda al lado (`agent_recommendation`) y el dossier muestra las dos.

Cada una de estas peticiones tiene un tope de tokens (`decision_max_tokens`, 16 000, o sea unos $0.65 como máximo). En la corrida real costaron entre $0.09 y $0.16. A un dossier de una corrida anterior que no tenga esta decisión solo se le aplica este paso, así que la investigación no se repite ni se vuelve a pagar.

### 5. Guardias que no dependen del modelo
Cada cita tiene la forma `{source, locator, quote}`, por ejemplo `paper.pdf · p.4 · "C statistic was 0.900"` o `R3 · "AUC = 0.901"`. `citations.py` comprueba que el archivo, la página, las líneas o la corrida existan y que el texto citado esté de verdad ahí. Al comparar, normaliza espacios, guiones, ligaduras y signos.

| Caso | Qué hace el sistema |
|---|---|
| Cita a un archivo, página o corrida que no existe, o cuyo texto no aparece en la fuente | La descarta y la lista en el apéndice B |
| Número con el decimal corrido (1.25 contra 12.5) | No cuenta como coincidencia, porque los puntos decimales se conservan al comparar |
| La cita existe, pero en otra página o línea | La corrige y anota la corrección |
| La cita apunta a la corrida R*n* equivocada y el texto lo imprimió otra | La mueve a la corrida correcta y lo anota |
| Cita a una página escaneada (PDF sin capa de texto en la mayoría de sus páginas) | Acepta la página y la marca como "cita no comprobable". En un PDF normal, una página de figura sin texto se sigue comprobando |
| Veredicto sin ninguna cita válida | Lo baja a Cannot be assessed |
| "Verified" o "Contradicted" sin citar una corrida o un archivo de datos | Pasa a Impossible to assess |
| Afirmación que quedó sin evaluar | Se agrega igual, como Cannot be assessed |
| Estadístico reportado con su p-valor: t, F, χ², r y z en estilo APA, y OR/RR/HR con IC del 95 % | `src/statcheck.py` recalcula el p a partir del estadístico y sus grados de libertad, con margen para el redondeo de ambos. Es la idea de *statcheck* (Nuijten et al. 2016). En las razones, el IC y el p tienen que coincidir en significancia. Funciona con papers de cualquier campo y no necesita los datos. Antes de investigar, el agente recibe la lista de los que no cuadran, con página y cita textual, y tiene que comprobarlos con `run_python`, porque puede ser un test de una cola, una corrección por comparaciones múltiples o una errata. El resultado queda en el apéndice B del dossier |

### 6. Resumen de la colección
`collection_summary.py` busca solapamientos entre los papers:
- archivos idénticos (por hash);
- accesiones y repositorios compartidos: GEO, dbGaP, SRA, Zenodo, Dryad, figshare, Dataverse, ICPSR, OSF, PDB...;
- nombres de cohortes y datasets conocidos de varios campos: Framingham, UK Biobank, PSID, ImageNet, ERA5, SDSS...

Los nombres se comparan como palabras completas, así que "cocoa" no se confunde con "COCO". Con eso y con los dossiers, el modelo escribe qué hallazgos chocan entre sí, qué estudios comparten datos y qué evidencia haría falta.

## Reglas que respeta
- La única evidencia es la colección. No hay búsqueda web ni ninguna fuente externa; las herramientas solo leen la carpeta del paper.
- El código que escribe el modelo corre en otro proceso, sobre una copia temporal, con límite de tiempo y sin variables de entorno secretas, así que la API key nunca llega a ese código. Además, `src/sandbox_guard.py` instala un *audit hook* de Python que bloquea la red (la búsqueda web queda imposible, además de prohibida en el prompt), impide lanzar otros programas e impide leer archivos del usuario fuera de la copia de trabajo. Hay tests que lo comprueban. Es un guardia de política y no un sandbox del sistema operativo; en Kaggle, además, todo corre dentro de un contenedor desechable.
- En el repo no hay credenciales. La key va en una variable de entorno o en *Kaggle Secrets*.
- Los datos de la competición no están en el repo. `.gitignore` deja fuera los PDF, la colección y las salidas de los papers de la competición, porque citan los papers. Sí se publican `outputs/run_details.json` y `outputs/ab_medium/run_details.json` (modelos, tokens, costo y tiempo, sin texto de los papers) y la salida completa del benchmark sintético en `outputs/benchmark/`.
- Nadie edita a mano la salida que se evalúa.

## Instalación y uso

### En tu PC (Windows, Linux o Mac, sin GPU)
```powershell
pip install -r requirements.txt
$env:ANTHROPIC_API_KEY = "<tu key>"          # Linux/Mac: export ANTHROPIC_API_KEY=...
python -m src.review --collection ruta\AI_Robotix_Hackathon_Papers --out outputs
```
Otras opciones:
```powershell
python -m src.review --collection ... --papers 01                 # solo un paper (prueba barata)
python -m src.review --collection ... --set claude_effort=medium   # más barato y rápido (medido arriba)
python -m src.review --collection ... --set dossier_language=Spanish
python -m src.review --collection ... --llm local                  # modelo local gratis (necesita GPU)
python -m src.review --collection ... --set parallel_papers=3      # 3 papers a la vez: mismo costo, menos tiempo
python -m src.review --collection ... --set budget_usd=20          # gasto máximo sumando todas las corridas
```

### En Kaggle
1. Importa `notebooks/kaggle_review.ipynb`.
2. En *Add Input* agrega la colección. En *Add-ons > Secrets* agrega `ANTHROPIC_API_KEY`. Activa Internet: se usa para clonar el código de este repositorio y para llegar a la API.
3. Dale a *Run All*. Los resultados quedan en `/kaggle/working/outputs/` y en `outputs.zip`.

Si prefieres una copia fija del código en vez de clonarlo, sube `kaggle_upload/claim-tracer-src.zip` como Dataset `claim-tracer-src` y agrégalo también en *Add Input*. El zip se genera con `python scripts/build_review_notebook.py`.

### Probar sin API key
```powershell
python scripts/make_sample_collection.py      # colección sintética de 2 papers (incluye una inconsistencia plantada)
python -m pytest -q -p no:anyio               # todos los tests; el bucle de Claude y la rúbrica se prueban con un cliente falso
python -m src.review --collection data\sample_collection --out outputs_demo --llm mock   # el flujo completo, sin modelo y gratis
```

## Evaluación con errores sembrados
Los 5 papers de la competición no traen respuestas correctas, así que con ellos no se puede saber cuántos errores se le escapan al sistema. Para medirlo, `scripts/make_benchmark.py` genera 4 papers sintéticos de 4 campos, con datos simulados en formatos que no salen en la colección. Tres tienen errores puestos a propósito y el cuarto es un control sin errores:

| Paper | Campo | Datos y código | Errores sembrados | Decisión esperada |
|---|---|---|---|---|
| 01 Rivera 2024 | Psicología | SPSS `.sav` | p = .021 con t(58) = 1.60 (el p real es .115) · una media imposible para n = 30 en una escala de enteros (GRIM) | Reject o Major |
| 02 Okafor 2023 | Economía | Parquet + código Stata `.do` | el resumen dice 1.51, el doble del β = −0.75 de la Tabla 2 | Major |
| 03 Lindqvist 2022 | Física | MATLAB `.mat` + `.m` | una constante de resorte con dígitos traspuestos (521.8 en vez de 512.8) · un R² declarado mayor que 0.999 que con los datos da 0.987 | Major |
| 04 Tanaka 2021 | Clima | `.zip` de CSV por estación | ninguno (es el control: mide las falsas alarmas) | Accept o Minor |

Los papers no dicen que son de prueba, y la clave de respuestas (`data/benchmark_key.json`) está fuera de la carpeta que lee el agente. `scripts/score_benchmark.py` da un error por encontrado si su número aparece en algo que el dossier marca como problema: un veredicto Contradicted, Not supported o Partially supported, un problema documentado o un chequeo de datos fallido. Lo que se marca sin corresponder a un error sembrado se lista aparte para leerlo a mano, porque puede ser una falsa alarma o un hallazgo real.
```powershell
python scripts/make_benchmark.py                                             # gratis, determinista
python -m src.review --collection data\benchmark --out outputs\benchmark --set budget_usd=4 max_cost_per_paper=1.5
python scripts/score_benchmark.py --out outputs/benchmark                    # -> outputs/benchmark/benchmark_score.md
```
Resultado de la corrida del 2026-12-07 (Claude Fable 5.2, `effort=high`): encontró los 5 errores sembrados, las 4 decisiones salieron como se esperaba y el control quedó en Accept con confianza High. En total costó $2.91 y tardó 8.5 min, entre $0.51 y $0.87 por paper (de 88 a 153 s).

| Paper | Errores encontrados | Otras marcas | Decisión | Costo | Tiempo |
|---|---|---|---|---|---|
| Rivera (psicología) | 2 / 2 | 5 | Reject | $0.87 | 153 s |
| Okafor (economía) | 1 / 1 | 3 | Major revision | $0.71 | 125 s |
| Lindqvist (física) | 2 / 2 | 4 | Reject | $0.69 | 112 s |
| Tanaka (clima, control) | sin errores | 1 | Accept (High) | $0.51 | 88 s |

Leímos las "otras marcas" una por una y ninguna es falsa. Algunas son consecuencia de los errores sembrados: si el p real es .115, la conclusión de Rivera se cae, y si el resorte C no es lineal, no sirve como sensor lineal. Otras son rarezas reales de nuestros datos simulados que no habíamos visto: un participante de 16 años en una muestra de universitarios, una variable de población que salta de un año a otro y extensiones guardadas con más decimales de los que da el instrumento. El resto son observaciones ciertas sobre el texto; Okafor, por ejemplo, tiene una "Tabla 2" pero ninguna Tabla 1.

La única marca en el control también es cierta. El paper dice que el paquete trae código de análisis y no lo trae; es un defecto de nuestro generador, que pone esa frase en todos los papers.

Hubo que corregir la clave, y lo dejamos a la vista. Para Lindqvist la clave decía Major revision y el sistema dio Reject. La conclusión principal de ese paper es que "los tres resortes cumplen la ley de Hooke", y el resorte C no la cumple, así que el criterio 1 de la rúbrica (Reject) también vale. Después de la corrida ampliamos la clave a "Reject o Major". Con la clave original habrían sido 3 de 4 decisiones.

El error de p-valor de Rivera también lo detectó el chequeo estadístico determinista antes de que el agente empezara a trabajar.

## Salidas
| Archivo | Contenido |
|---|---|
| `dossiers/<paper>.md` | El dossier para leer: secciones 1 a 7, el apéndice A con cada análisis (código y salida), el B con las guardias aplicadas y el C con los detalles de ejecución |
| `dossiers/<paper>.json` | Lo mismo en JSON, con cada cita verificada (`valid`, `quote_verified`, `location`) y el registro de llamadas a herramientas |
| `runs/<paper>/R<n>.py`, `.txt` | Cada script que corrió el agente y su salida completa |
| `collection_summary.md`, `.json` | Tabla por paper, conflictos, datos compartidos y evidencia que falta |
| `run_details.json` | Modelos, versiones, tokens, costo y tiempo por paper y en total |

## Detalles de ejecución (run details)
El resumen para los jueces, con la tabla de resultados por paper, está en [`docs/kaggle_writeup.md`](docs/kaggle_writeup.md).

| | |
|---|---|
| Modelo principal | Claude Fable 5.2 (`claude-fable-5-2`) por la API de Anthropic, el modelo más capaz disponible para todos los clientes. Con el mismo código se puede usar `--set claude_model=claude-opus-5-5`, que cuesta la mitad. Usa *adaptive thinking*, `effort=high`, respuestas en streaming, *prompt caching* y *structured outputs* para la decisión con rúbrica y el resumen de la colección |
| Respaldo si el modelo rechaza una petición | El *server-side fallback* de Anthropic (`fallbacks: "default"`, beta `server-side-fallback-2026-07-01`) |
| Modelo local alternativo | `Qwen/Qwen2.5-7B-Instruct` (Apache-2.0) en 4 bits, en una GPU T4; si falta `bitsandbytes` (la imagen actual de Kaggle no lo trae), se carga en fp16 en las 2 T4. No cuesta nada ni necesita key, pero la calidad es menor |
| Proveedores externos | Solo Anthropic. Sin búsqueda web |
| Dependencias | Están en `requirements.txt`; las versiones exactas de cada corrida quedan en `run_details.json` |
| Precio de Fable 5.2 | $8 por millón de tokens de entrada, $40 por millón de salida y $0.20 por millón leídos de la caché |
| Control de gasto | Hay un tope por paper (`max_cost_per_paper`, $5): cuando se alcanza, el agente deja de investigar y escribe el dossier con lo que tiene. Hay otro por corrida (`max_cost_total`, por defecto $5 por paper más $1, para que ninguna colección quede a medias): cuando se alcanza, no empieza papers nuevos. Con `resume`, un paper que ya se revisó con el mismo modelo y sin error se reutiliza y no se paga dos veces. El presupuesto entre corridas (`budget_usd`) es opcional; nuestras corridas usaron `--set budget_usd=20`. Cada paso pagado se anota en `outputs/spend_ledger.jsonl`, y un paper solo empieza si su tope todavía cabe en lo que queda. Si un paper termina con error, queda en la colección marcado como no evaluado y la corrida sigue con los demás, porque un paper sin revisión vale cero. Una key inválida o la falta de crédito sí detienen todo de inmediato. Para depurar, `--set stop_after_failed_paper=true` detiene la corrida en el primer error y así no se paga el mismo fallo en los demás. La respuesta del modelo se guarda en `<paper>.raw.json` antes de procesarla. La decisión con rúbrica tiene su propio tope de tokens (`decision_max_tokens`) y solo corre si quedan al menos $0.50 de presupuesto |
| Tiempo y costo de la colección (5 papers) | Unos $13.93 y 37 min (corrida real del 2026-12-07, papers en serie, Python 3.14.3, `anthropic` 2.17.0). Por paper, investigación más decisión con rúbrica: 01 $2.16 + $0.10 / 278 s + 11 s · 02 $2.46 + $0.12 / 349 s + 14 s · 03 $1.07 + $0.09 / 145 s + 12 s · 04 $2.65 + $0.13 / 381 s + 14 s · 05 $4.62 + $0.16 / 890 s + 20 s. El resumen de la colección costó $0.36 y tardó 32 s, y la carga inicial de la colección tarda alrededor de 1 min. En total hubo 52 llamadas a la API, 190 mil tokens de salida y 3.34 millones leídos de la caché. Salieron 5 dossiers sin error, 488 citas verificadas contra el texto (todas las que quedaron; se descartaron 2) y 32 análisis ejecutados. Dos de esos análisis fallaron por errores en el código del propio modelo, y él mismo los corrigió en el intento siguiente. Las recomendaciones fueron 2 Minor revision y 3 Major revision, cada una con su criterio de la rúbrica. La decisión con rúbrica se agregó después de la primera corrida y se aplicó a esos mismos dossiers sin repetir la investigación. Las cifras exactas están en `run_details.json` |

## Una falla documentada
El sistema recomendó Minor revision para los 5 papers, aunque su propia evidencia pedía más en 3 de ellos.

En la corrida real del 2026-12-07, el agente cerró los cinco dossiers con Minor revision (Medium), y sus propios análisis decían otra cosa. En Strittmatter 1993, la corrida R1 muestra que el Z = 2.44 reportado no sale con ninguna fórmula estándar (con los mismos datos da entre 3.43 y 5.33) y el paper no dice qué test usó. En Cohen 2018 documentó que los controles son mucho más jóvenes que los casos (37.2 % contra 3.5 % menores de 40) y que la edad sola ya da un AUC de 0.689. Aun así, lo llamó todo "problemas de reporte que se pueden corregir sin cambiar las conclusiones".

La causa es que la recomendación era un juicio global, sin criterios escritos. El agente se ancló en que "la dirección del hallazgo principal se sostiene", y eso era cierto en los cinco papers. La decisión no seguía la evidencia que el mismo agente acababa de producir y, sin reglas escritas, tampoco había forma de auditar por qué un paper recibía una decisión y no otra.

La corrección es la rúbrica fija de la sección 4 (`src/decision.py`). Una petición aparte, sin herramientas, elige el primer criterio que se cumple, y el código saca la decisión de ese criterio. Esa petición no ve la recomendación original, para no anclarse en ella, y la confianza depende de cuántas afirmaciones centrales se recalcularon. La aplicamos a los mismos 5 dossiers sin repetir la investigación, por $0.60 en total.

Con la rúbrica, 3 de los 5 pasaron a Major revision, cada uno con su criterio:

| Paper | Agente | Rúbrica | Criterio |
|---|---|---|---|
| Meigs 2008 | Minor | Minor (Medium) | 6: el 17.7 frente al 18.0 es un desajuste entre texto y tabla en una afirmación no central |
| Cohen 2018 | Minor | Major (High) | 4: los controles son más jóvenes y la especificidad puede estar inflada |
| Strittmatter 1993 | Minor | Major (High) | 3: el test del resultado central no está identificado y no reproduce el Z |
| Parsons 2008 | Minor | Major (Medium) | 4: la supervivencia por IDH1 no está ajustada por edad (unos 20 años de diferencia) |
| Mathys 2019 | Minor | Minor (High) | 6: lo central se reproduce desde las tablas suplementarias |

La recomendación original sigue en cada `dossiers/<paper>.json` (`agent_recommendation`) y en la sección 7 del dossier, así que el cambio se puede auditar.

Queda un límite: decidir qué afirmaciones son "centrales" y si un diseño "puede sesgar" sigue siendo un juicio del modelo. En Mathys 2019, la corrección por comparaciones múltiples se describe como FDR pero se comporta como Holm. La decisión lo trató como un error de etiqueta (Minor) y anotó que una lectura más estricta lo llevaría al criterio 3 (Major).

Tests: `test_rubric_decision_comes_from_the_criterion_and_confidence_from_the_evidence`, `test_rubric_decision_with_no_valid_criterion_keeps_the_agents_recommendation`, `test_reused_dossier_gets_the_rubric_decision_without_a_new_investigation`, `test_decision_only_step_respects_the_budget`.

### Citas en el lugar equivocado
El verificador encontró 3 citas cuyo texto no estaba donde el modelo decía. En Parsons 2008, una fila `BR28P 0 0 1` aparecía citada como salida de R2, pero la había impreso R1. Ahora el verificador la mueve a la corrida correcta, como ya hacía con páginas y líneas equivocadas, y la cita queda válida. En Mathys 2019 había dos etiquetas `2 2` dibujadas dentro de una figura; no están en el texto del PDF y no se pueden comprobar, así que se descartan. Desde entonces el prompt pide citar la leyenda de la figura en esos casos.

### Re-verificación gratis de los dossiers ya pagados
Al reutilizar un dossier, el sistema vuelve a aplicar las guardias actuales sobre la respuesta guardada del modelo (`<paper>.raw.json`) y sobre las corridas guardadas, sin llamar a la API (`_reverify_reused` en `src/review.py`). Así la corrección de las citas llegó al dossier de Parsons, que pasó de 106 a 107 citas válidas con los mismos veredictos y la misma decisión. Los otros 4 dossiers quedaron idénticos.

### Otra falla, de infraestructura
En la primera corrida real (paper 01, Meigs 2008, con Claude Fable 5.2) perdimos $2.25 de investigación en el último paso.

El agente investigó durante 296 s: corridas R1 a R3 y más, con los totales de la Figura 1B, las tablas de reclasificación y los odds ratios por variante. Al pedir el dossier final con *structured outputs* (`output_config.format` con el esquema JSON), la API respondió `400 The compiled grammar is too large ... Simplify your tool schemas or reduce the number of strict tools`. El paper quedó con `error` y sin dossier.

El esquema repetía el objeto de la cita 8 veces, la petición llevaba además las 4 herramientas y el compilador de gramática de la API lo rechazó por tamaño. Había otro problema escondido: cambiar el formato de salida a mitad de la conversación invalida la caché, así que, aunque esa última llamada hubiera funcionado, habría pagado todo el historial a precio completo.

Lo corregimos en cuatro partes:
1. El esquema define la cita una sola vez (`$defs`/`$ref`).
2. El dossier final se pide con el esquema dentro del mensaje y se valida en código, con la misma forma de petición que el resto del bucle, así que la caché no se pierde.
3. Si una petición con esquema recibe ese 400, que no se cobra, el agente la repite con el esquema en texto y conserva todo el trabajo.
4. Si ningún paper sale bien, no se paga el resumen de la colección.

Tests: `test_grammar_too_large_falls_back_to_schema_in_text`, `test_claude_agent_loop_with_fake_client`.

### Registro completo de fallas
Estas son todas las fallas que tuvo el sistema en corridas reales y cómo quedaron. Se pueden comprobar con los tests, con los `run_details.json` publicados y, si corres el sistema, con `outputs/`.

| # | Falla | Costo | Causa | Corrección | Estado |
|---|---|---|---|---|---|
| 1 | La petición final fue rechazada con un `400 compiled grammar is too large` (paper 01, primera corrida) | $2.25 | El esquema del dossier era demasiado grande junto a las herramientas | La cita se define una vez, el esquema va en el mensaje y se valida en código, y hay un reintento automático si vuelve el 400 | Corregida y verificada: la corrida completa siguiente terminó los 5 papers sin error. Test: `test_grammar_too_large_falls_back_to_schema_in_text` |
| 2 | Un paper falló al instante con `401 Invalid bearer token`, y aun así se intentó el resumen de la colección | $0 | `ANTHROPIC_API_KEY` no estaba puesta en esa terminal y el SDK usó otro token que había en el entorno, el de otra aplicación | Solo se usa `ANTHROPIC_API_KEY`, pasada explícitamente, y si falta el programa se detiene al arrancar. Un 401/403 o la falta de crédito detienen toda la corrida. Sin papers buenos no se paga el resumen | Corregida y verificada: las corridas siguientes autenticaron bien. Tests: `test_bad_credentials_stop_the_whole_run`, `test_a_failed_paper_stops_the_run_and_every_cent_is_in_the_ledger` |
| 3 | Recomendación Minor revision para los 5 papers, en contra de la propia evidencia (la falla documentada de arriba) | Ninguno extra | Juicio global sin criterios escritos | Rúbrica fija, decisión derivada en código y confianza limitada por la evidencia | Corregida y verificada en la corrida de decisión ($0.60): 3 de 5 pasaron a Major. Sigue abierto un límite: qué es "central" lo juzga el modelo |
| 4 | 2 de 32 análisis del modelo fallaron por errores en su propio código: R5 de Mathys (`TypeError` al formatear texto) y R11 de Mathys (`applymap`, que pandas 3 eliminó) | Incluido en la corrida | Errores de programación del modelo; el de `applymap`, por usar una función que ya no existe en la versión instalada | El agente lee el error y repite, y R6 y R12 corrieron bien. Para prevenirlo, `run_python` ahora le dice al modelo qué versiones están instaladas (pandas 3.0.2, numpy 2.4.4, ...) y que `applymap` ya no existe | Corregida. En la corrida la corrigió el propio agente, y el error de versión ya se previene en el código (test: `test_run_python_tells_the_model_the_installed_library_versions`). Un error de programación común, como el `TypeError`, puede volver a pasar; es normal y el agente lo corrige solo |
| 5 | 3 citas cuyo texto no estaba donde el modelo dijo: una fila en Parsons (R2) y dos etiquetas de figura en Mathys | Ninguno extra | En Parsons, el modelo citó la corrida equivocada. En Mathys, citó texto dibujado dentro de una figura | El verificador mueve una cita a la corrida que de verdad imprimió el texto, el prompt pide citar la leyenda cuando el valor está dentro de una figura y los dossiers guardados se re-verifican gratis | Corregida. Parsons quedó con 107 de 107 citas válidas (tests: `test_quote_cited_to_the_wrong_run_is_moved_to_the_run_that_printed_it`, `test_reused_dossier_is_re_verified_with_the_current_guards_for_free`). Las 2 citas de Mathys siguen descartadas en ese dossier, porque un texto dentro de una imagen no se puede comprobar; la regla nueva aplica a las corridas nuevas (test: `test_prompt_says_how_to_cite_a_value_read_from_a_figure`). Ninguna cita falsa llega a un dossier |

## Estructura del código
| Archivo | Qué hace |
|---|---|
| `src/collection.py` | Carga las carpetas e indexa páginas, archivos y pasajes |
| `src/agent_tools.py` | `list_files`, `read_file`, `search` y `run_python` (sandbox) |
| `src/sandbox_guard.py` | Audit hook del código generado: sin red, sin otros programas y sin archivos del usuario |
| `src/agent.py` | Bucle del agente: Claude (SDK oficial `anthropic`), local (Qwen) y mock (para los tests) |
| `src/prompts.py` | Todos los prompts y esquemas JSON, juntos en un solo lugar para poder publicarlos |
| `src/citations.py` | Verificador de citas |
| `src/statcheck.py` | Recalcula el p-valor de cada estadístico reportado en el paper (cualquier campo, sin datos) |
| `scripts/make_benchmark.py`, `score_benchmark.py` | Benchmark de 4 campos con errores sembrados y su puntuación |
| `src/dossier.py` | Guardias y salida en Markdown |
| `src/decision.py` | Recomendación con la rúbrica fija: la decisión sale del criterio y la confianza queda limitada por la evidencia |
| `src/collection_summary.py` | Solapamientos y resumen de la colección |
| `src/review.py` | Línea de comandos y orquestación; escribe `run_details.json` |
| `src/usage.py` | Tokens y costo |
| `src/pipeline.py`, `verify.py`, `retrieve.py` | La primera versión: un rastreador de afirmación a evidencia (BM25 + NLI). La herramienta `search` lo usa |

### Experimento previo con SciFact
Antes de conocer el formato final, probamos un rastreador de afirmación a evidencia con las 340 afirmaciones de SciFact dev. El mejor resultado lo dio NLI con DeBERTa-v3-large sobre BM25, embeddings y un reranker: macro-F1 de 0.78 y recall@3 de 0.87. Ese buscador BM25 es el que usa hoy la herramienta `search` del agente. Los detalles están en `notebooks/kaggle_scifact_test.ipynb` y `src/pipeline.py`.

## Licencias
Claim Tracer se publica con la licencia MIT (ver [`LICENSE`](LICENSE)).

El código usa solo dependencias con licencias OSI que permiten uso comercial: anthropic (MIT), pdfplumber (MIT), pandas, numpy, scipy, scikit-learn, statsmodels y sympy (BSD), openpyxl y rdata (MIT), xlrd y h5py (BSD), pyarrow y pyreadstat (Apache-2.0), y Qwen2.5-7B-Instruct (Apache-2.0). PyMuPDF (AGPL) es opcional y solo se usa si pdfplumber no está instalado.
