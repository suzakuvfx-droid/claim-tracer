# Claim Tracer: un revisor automático que intenta reproducir artículos científicos

Subtítulo: rehace los análisis con los datos de cada paper, cita cada hallazgo en su fuente exacta y decide con una rúbrica fija.

Repositorio: https://github.com/suzakuvfx-droid/claim-tracer · Video: https://drive.google.com/file/d/1y6NkfplDBtR1BvPKa7KHYnteeVBZzogn/view?usp=sharing

## Qué hace
Para cada paper de la colección, un agente (Claude Fable 5.2) lee el `paper.pdf`, los datos, los suplementos y el README. Después rehace los análisis en Python con esos datos y compara sus números con los que reportaron los autores.

Por cada paper sale un dossier con un resumen de hasta 150 palabras, las afirmaciones numeradas, un veredicto por afirmación, el chequeo de datos y código, los *reporting gaps*, preguntas para los autores y una recomendación con su nivel de confianza. Al final se escribe un resumen de toda la colección.

Cada hallazgo dice de dónde sale: archivo y página, archivo y línea, o la corrida de análisis R*n*. El código comprueba cada cita antes de aceptarla.

## Por qué tarda minutos y cuesta dólares
Un revisor que hace una sola llamada al modelo tarda segundos y cuesta centavos, pero solo opina sobre el texto: no rehace ningún cálculo y nadie comprueba sus citas. Un estudio de 2025 (SPOT, arXiv 2505.11855) probó los modelos más fuertes leyendo el paper directamente, en 83 papers con errores confirmados: el mejor encontró el 21 % de los errores, con un 6 % de precisión. Por eso Claim Tracer no le pide una opinión al modelo, lo pone a investigar.

Con los $2.72 y los 7 min de un paper promedio se paga trabajo que se puede comprobar: unos 6 análisis en Python con los datos de los autores (32 en los 5 papers), unas 98 citas por paper comprobadas por código en su archivo, página o línea (488 en total; 2 descartadas) y una decisión tomada con una rúbrica fija. Una cita que no aparece en su fuente se descarta antes de escribir el dossier, y en esta competición una cita inventada vale cero.

El gasto sigue al trabajo que permiten los datos: Strittmatter, con un solo análisis posible, costó $1.17 y 2.6 min; Mathys, con 13, $4.78 y 15 min. En el benchmark, con papers más cortos, fueron entre $0.51 y $0.87 y menos de 3 min. Hay un tope de $5 por paper, y quien prefiera velocidad tiene `effort=medium` (29 % más barato y 33 % más rápido, medido) y `parallel_papers`.

## Resultados en la colección (corrida real del 2026-12-07)

| Paper | Afirmaciones | Verified | Contradicted | Imposible de evaluar | Análisis | Citas válidas | Recomendación | Costo | Tiempo |
|---|---|---|---|---|---|---|---|---|---|
| 01 Meigs 2008 | 7 | 3 | 1 | 3 | 4 | 89 | Minor (Medium) | $2.27 | 288 s |
| 02 Cohen 2018 | 8 | 6 | 1 | 1 | 9 | 97 | Major (High) | $2.58 | 363 s |
| 03 Strittmatter 1993 | 7 | 4 | 1 | 2 | 1 | 73 | Major (High) | $1.17 | 158 s |
| 04 Parsons 2008 | 8 | 6 | 0 | 2 | 5 | 107 | Major (Medium) | $2.78 | 395 s |
| 05 Mathys 2019 | 8 | 6 | 1 | 1 | 13 | 122 | Minor (High) | $4.78 | 910 s |

La colección completa costó $13.93 y tardó unos 37 min, con los papers en serie y el resumen de la colección incluido. Hubo 52 llamadas a la API y 488 citas comprobadas en su fuente. Se descartaron 2 citas porque citaban texto dibujado dentro de una figura. Ningún paper terminó con error.

Tiempo y costo por paper:
- Unos $2.72 y 7 min de promedio (Claude Fable 5.2, `effort=high`).
- Va de $1.17 a $4.78 y de 2.6 a 15 min. El costo sube con la cantidad de análisis que permiten los datos; Mathys, con 13 corridas, fue el más caro.
- El tope es de $5 por paper. El resumen de la colección suma unos $0.36 y 32 s.
- El 55 % del costo son tokens de salida (incluido el razonamiento del modelo) y el 41 % es escritura en la caché de prompts. Leer de la caché cuesta 40 veces menos que la entrada normal.
- Con `--set parallel_papers=3` se revisan 3 papers a la vez. Cuesta lo mismo y el tiempo total baja. La corrida que medimos fue en serie.

También probamos bajar el esfuerzo, en Strittmatter 1993. Con `effort=medium` costó $0.89 y tardó 106 s; con `high`, $1.26 y 158 s. Es un 29 % menos de costo y un 33 % menos de tiempo, con el mismo hallazgo central y la misma decisión, pero revisó menos: 6 afirmaciones en vez de 7, 45 citas en vez de 73 y confianza Medium en vez de High. Dejamos `high` por defecto, y `--set claude_effort=medium` queda como opción barata.

Dos hallazgos concretos:
- En Meigs 2008, el texto reporta un puntaje genético medio de 17.7 en quienes desarrollaron diabetes. Sumando los conteos de la Tabla 2 del propio paper, el agente obtiene 18.00 (N = 255). Si los genotipos faltantes se cuentan de otra forma sale 18.04, así que eso no explica la diferencia. Corrida R4.
- En Strittmatter 1993, el paper reporta Z = 2.44 para la diferencia de frecuencia de APOE ε4 (0.50 contra 0.16). Con los mismos datos, las fórmulas estándar dan entre 3.43 y 5.33, y el paper no dice qué test usó. El hallazgo se sostiene, y con más fuerza, pero ese número no se reproduce. Corrida R1.

## Cómo funciona
1. Primero lee. El PDF se manda como PDF, así el modelo ve las figuras y las tablas. Aparte, `pdfplumber` saca el texto página por página, que sirve para verificar citas y para buscar. Se indexan CSV, TSV, XLSX, XLS, DOCX, PDF y cualquier archivo de texto o código, que se reconoce por el contenido, tenga la extensión que tenga. Los formatos binarios se abren en `run_python`, y la lista de archivos le dice al agente con qué lector: R (`.rda`/`.rds`, sin tener R instalado), Parquet/Feather, Stata, SPSS, SAS, MATLAB, HDF5/netCDF, NumPy y archivos comprimidos. Si el PDF es un escaneo sin texto, el agente lo lee en el PDF adjunto y cita la página.
2. Después comprueba con herramientas. El agente solo puede tocar la carpeta del paper y tiene cuatro herramientas: `list_files`, `read_file`, `search` y `run_python`. `run_python` corre en otro proceso, sobre una copia temporal, con tiempo límite y sin variables secretas, y un *audit hook* de Python bloquea la red, los subprocesos y los archivos del usuario fuera de esa copia. Cada ejecución se guarda (código y salida) como evidencia que se puede citar.
3. El dossier vuelve como JSON con un esquema fijo y se valida en código.
4. Luego se aplican guardias escritas en código, que no dependen del modelo:
   - Una cita cuyo texto no aparece en la página, línea o corrida que indica se descarta.
   - Un veredicto sin citas válidas pasa a *Cannot be assessed*.
   - Un "Verified" o "Contradicted" que no cita un análisis o un archivo de datos pasa a *Cannot be assessed*.
   - Si no hay datos, el sistema no inventa.
   - Hay un chequeo estadístico que no necesita los datos (`src/statcheck.py`, con la idea de *statcheck*). Recalcula el p-valor de cada t, F, χ², r y z reportado y comprueba que el IC del 95 % de cada OR/RR/HR coincida con su p, con margen para el redondeo. El agente recibe los que no cuadran, con página y cita, y los comprueba con `run_python`. Funciona con papers de cualquier campo.
5. La decisión sale de una rúbrica fija: seis criterios ordenados, de *Reject* a *Minor*, los mismos para todos los papers. Una petición corta y sin herramientas lee el dossier terminado y nombra el primer criterio que se cumple, y el código deriva la decisión de ese criterio. La confianza queda limitada por cuántas afirmaciones centrales se recalcularon de verdad. Que falten datos baja la confianza, pero no empeora la decisión.
6. Por último viene el resumen de la colección. El código detecta los archivos idénticos y las cohortes o accesiones compartidas, y con eso el modelo escribe los conflictos, los datos compartidos y la evidencia que falta.

El prompt no da por hecho ningún campo y pide los métodos de cada uno: coeficientes de regresión, tamaños de efecto, métricas de modelos, magnitudes físicas. Si los autores dejaron código en R, MATLAB, Stata o Julia, el agente lo lee y lo vuelve a escribir en Python. Las derivaciones se comprueban numéricamente con sympy, numpy o scipy. Para encontrar datos compartidos, el sistema reconoce repositorios generales (Zenodo, Dryad, figshare, Dataverse, ICPSR, OSF, PDB) y datasets de varios campos.

Para el gasto hay un tope por paper ($5) y otro por corrida, que crece con el número de papers para que ninguna colección quede a medias. Además se puede fijar un presupuesto entre corridas, con un registro de gasto; nuestras corridas usaron `budget_usd=20`. Al reanudar no se paga dos veces lo que ya se hizo. Si un paper falla, queda marcado como no evaluado y la corrida sigue con los demás; una key inválida o la falta de crédito detienen todo.

## Evaluación con errores sembrados
Los papers de la competencia no traen respuestas, así que con ellos no se puede saber cuántos errores se le escapan al sistema. Para medirlo, `scripts/make_benchmark.py` genera 4 papers de 4 campos con datos simulados en formatos que la colección no tiene:
- psicología, con SPSS: un p imposible para su t y una media imposible por GRIM;
- economía, con Parquet y código Stata: un efecto reportado al doble de lo que dice su tabla;
- física, con MATLAB: dígitos traspuestos y un R² inflado;
- clima, con un `.zip` de CSV: un control sin errores, que mide las falsas alarmas.

Los papers no dicen que son de prueba y la clave de respuestas queda fuera de la carpeta del agente. `scripts/score_benchmark.py` puntúa los dossiers.

Encontró los 5 errores, las 4 decisiones salieron como se esperaba y el control quedó en *Accept* (High). Costó $2.91 y 8.5 min en total, entre $0.51 y $0.87 por paper.

Leímos a mano todo lo demás que marcó el sistema y es cierto. Por ejemplo, un participante de 16 años en una muestra de universitarios, o una "Tabla 2" sin Tabla 1. En el control marcó una sola cosa, también cierta: el texto promete código que no está.

Hubo que corregir la clave, y lo dejamos dicho. Para física esperábamos *Major* y el sistema dio *Reject*. La conclusión principal ("los tres resortes cumplen la ley de Hooke") es justo lo que falla, así que el criterio 1 de la rúbrica también vale. Ampliamos la clave después de la corrida; con la original habrían sido 3 de 4 decisiones.

## Una falla documentada
El agente recomendó Minor revision para los 5 papers, aunque su propia evidencia pedía más en 3 de ellos. En Strittmatter, su corrida R1 mostraba que el estadístico central no se reproduce. En Cohen documentó que los controles son mucho más jóvenes que los casos (37.2 % contra 3.5 % menores de 40) y que la edad sola da un AUC de 0.689. Aun así, lo llamó "problemas de reporte".

La recomendación era un juicio global sin criterios escritos, y el agente se ancló en que "la dirección del hallazgo se sostiene".

Lo corregimos con la rúbrica fija (`src/decision.py`), que aplicamos a los mismos dossiers sin repetir la investigación, por $0.60. La petición que decide no ve la recomendación original. Con la rúbrica, Cohen, Strittmatter y Parsons pasaron a *Major revision*, cada uno con su criterio citado. La recomendación original sigue en cada dossier (`agent_recommendation`), así que el cambio se puede auditar.

Estas son todas las fallas que tuvimos; el detalle está en el README.

| Falla | Estado |
|---|---|
| La misma recomendación para los 5 papers, en contra de la evidencia | Corregida y verificada con la rúbrica fija; 3 de 5 pasaron a Major |
| `400 grammar too large` en la petición final, con $2.25 perdidos | Corregida y verificada; la corrida completa siguiente no tuvo errores |
| `401` por usar un token del entorno en vez de la key de la corrida, sin costo | Corregida y verificada. Solo se usa `ANTHROPIC_API_KEY`, y un 401 detiene la corrida |
| 2 de 32 análisis con errores en el código del propio modelo | El agente los corrigió en el intento siguiente (R6, R12). El error de versión de pandas ahora se previene, porque el agente recibe las versiones instaladas |
| 3 citas cuyo texto no estaba donde el modelo dijo | Corregida. Una cita a la corrida equivocada ahora se mueve a la correcta (Parsons quedó en 107 de 107, re-verificado gratis sobre la respuesta guardada). Para valores dentro de figuras, el prompt pide citar la leyenda. Ninguna cita falsa llega a un dossier |

## Detalles de ejecución
- La API key se lee solo de la variable de entorno `ANTHROPIC_API_KEY` (en Kaggle, de *Secrets*). No hay keys en el código, en el repo ni en este Writeup.
- El modelo es Claude Fable 5.2 (`claude-fable-5-2`) por la API de Anthropic, con *adaptive thinking*, `effort=high`, *prompt caching* y *structured outputs* para la decisión y el resumen. Si una petición es rechazada, entra el *server-side fallback* de Anthropic. No usa ningún otro proveedor ni búsqueda web.
- Como alternativa local y gratis está Qwen2.5-7B-Instruct (Apache-2.0), en 4 bits en una GPU T4, o en fp16 si falta `bitsandbytes`.
- Versiones: Python 3.14.3, `anthropic` 2.17.0, pdfplumber 0.11.11, pandas 3.0.2, numpy 2.4.4, scipy 1.18.1, statsmodels 0.15.0, scikit-learn 1.9.1, openpyxl 3.1.5, xlrd 2.0.2, rdata 1.1.0.
- Cada paper cuesta unos $2.72 y tarda unos 7 min de promedio (de $1.17 a $4.78 y de 2.6 a 15 min).
- La colección de 5 papers costó unos $13.93 y tardó unos 37 min. El detalle por paper está en `outputs/run_details.json`, que se genera en cada corrida.
- Hay 102 tests. El bucle de Claude se prueba con un cliente falso, sin gastar, y los tests incluyen papers de otras áreas: código MATLAB y Stata, datos Parquet y Stata, archivos comprimidos y PDF escaneados.

## Reglas
- La única evidencia es la colección. No hay búsqueda web y el código generado no tiene red.
- La API key va en una variable de entorno o en Kaggle Secrets, nunca en el repo.
- Los datos de la competencia no se publican.
- Nadie edita a mano la salida que se evalúa.

## Limitaciones
- Si un paper no trae datos por participante, sus números clave quedan como *Cannot be assessed*; en Meigs, por ejemplo, el estadístico C y los odds ratios ajustados.
- Qué es "central" y si un diseño "puede sesgar" lo sigue juzgando el modelo, aunque ahora dentro de una rúbrica escrita que se puede auditar.
- El texto que se extrae del PDF no incluye las etiquetas dibujadas dentro de las figuras. Las citas a esas etiquetas se descartan, aunque el modelo sí ve la figura.
- El código de los autores en R, MATLAB o Stata no se ejecuta; se reescribe en Python, así que una diferencia puede venir de esa traducción. El dossier muestra el código de cada corrida para revisarlo.
- En un PDF escaneado, las citas a sus páginas se aceptan sin comprobar el texto y quedan marcadas como tales.
- El chequeo estadístico solo reconoce resultados en formato estándar (estilo APA, o una razón con IC del 95 %). Lo que esté escrito de otra forma queda para el agente.
- El benchmark es pequeño (4 papers, 5 errores) y sintético. Mide errores numéricos y no fallas de diseño.

## Créditos y divulgación
- Dependencias: anthropic (MIT), pdfplumber (MIT), pandas, numpy, scipy, scikit-learn, statsmodels y sympy (BSD), openpyxl (MIT), xlrd (BSD), rdata (MIT), pyarrow y pyreadstat (Apache-2.0), h5py (BSD) y Qwen2.5-7B-Instruct (Apache-2.0).
- Antes de este sistema probamos un rastreador de afirmación a evidencia en SciFact (Wadden et al., 2020), con modelos NLI DeBERTa-v3 (MoritzLaurer), bge-small y un reranker MiniLM. No forma parte del sistema evaluado; de ese trabajo solo se usa el buscador BM25 propio.
