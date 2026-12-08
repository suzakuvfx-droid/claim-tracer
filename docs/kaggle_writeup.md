# Claim Tracer: un revisor IA que reproduce artículos científicos

**Subtítulo:** rehace los análisis con los datos de cada paper, cita cada hallazgo en su fuente exacta y decide con una rúbrica fija.

**Enlaces:** repositorio de GitHub: https://github.com/suzakuvfx-droid/claim-tracer · video: `<enlace>`

---

## Qué hace
Para cada paper de la colección, un agente (Claude Fable 5.2) lee el `paper.pdf`, sus datos, suplementos y README.
Luego **rehace los análisis en Python** sobre esos datos y compara sus números con los que reportaron los autores.

El resultado es un dossier por paper:
- resumen (≤150 palabras);
- afirmaciones numeradas;
- veredicto por afirmación;
- chequeo de datos y código;
- *reporting gaps*;
- preguntas para los autores;
- recomendación con nivel de confianza.

Al final escribe un resumen de la colección. **Cada hallazgo cita su fuente** (archivo + página, archivo + línea, o la corrida de análisis R*n*), y el código comprueba cada cita antes de aceptarla.

## Resultados en la colección (corrida real, 2026-12-07)

| Paper | Afirmaciones | Verified | Contradicted | Imposible de evaluar | Análisis | Citas válidas | Recomendación | Costo | Tiempo |
|---|---|---|---|---|---|---|---|---|---|
| 01 Meigs 2008 | 7 | 3 | 1 | 3 | 4 | 89 | Minor (Medium) | $2.27 | 288 s |
| 02 Cohen 2018 | 8 | 6 | 1 | 1 | 9 | 97 | Major (High) | $2.58 | 363 s |
| 03 Strittmatter 1993 | 7 | 4 | 1 | 2 | 1 | 73 | Major (High) | $1.17 | 158 s |
| 04 Parsons 2008 | 8 | 6 | 0 | 2 | 5 | 107 | Major (Medium) | $2.78 | 395 s |
| 05 Mathys 2019 | 8 | 6 | 1 | 1 | 13 | 122 | Minor (High) | $4.78 | 910 s |

**Colección completa:**
- $13.93 y ≈ 37 min, con los papers en serie y el resumen de la colección incluido.
- 52 llamadas a la API; 488 citas comprobadas en su fuente; 2 citas descartadas, porque citaban texto dibujado dentro de una figura.
- Ningún paper terminó con error.

**Tiempo y costo estimados por paper:**
- **≈ $2.72 y ≈ 7 min** en promedio (Claude Fable 5.2, `effort=high`).
- Rango: $1.17–$4.78 y 2.6–15 min. El costo sube con la cantidad de análisis que permiten los datos: Mathys, con 13 corridas, fue el más caro.
- Tope duro de $5 por paper. El resumen de la colección suma ≈ $0.36 y 32 s.
- De dónde sale el costo: 55 % son tokens de salida (incluye el razonamiento del modelo) y 41 % es escritura en la caché de prompts. Las lecturas de caché cuestan 40 veces menos que la entrada normal.
- Con `--set parallel_papers=3` se revisan 3 papers a la vez: el costo es el mismo y el tiempo total baja. La corrida medida fue en serie.
- **Prueba A/B de esfuerzo** (Strittmatter 1993): con `effort=medium` costó $0.89 y tardó 106 s; con `high`, $1.26 y 158 s. Es decir, 29 % menos costo y 33 % menos tiempo, con el mismo hallazgo central y la misma decisión. A cambio cubrió menos: 6 afirmaciones en vez de 7, 45 citas en vez de 73, y confianza Medium en vez de High. Dejamos `high` por defecto; `--set claude_effort=medium` es la opción barata.

Dos hallazgos concretos:
- **Meigs 2008.** El texto reporta un puntaje genético medio de 17.7 en quienes desarrollaron diabetes. Sumando los conteos de la Tabla 2 del propio paper, el agente obtiene 18.00 (N = 255). Contar los genotipos faltantes de otra forma da 18.04, así que no explican la diferencia. Corrida R4.
- **Strittmatter 1993.** El paper reporta Z = 2.44 para la diferencia de frecuencia de APOE ε4 (0.50 vs 0.16). Con los mismos datos, las fórmulas estándar dan entre 3.43 y 5.33, y el paper no describe el test. El hallazgo es real, incluso más fuerte, pero ese número no se reproduce. Corrida R1.

## Cómo funciona
1. **Lectura.**
   - El PDF se envía como PDF, para que el modelo vea figuras y tablas.
   - En paralelo, `pdfplumber` extrae el texto por página, que se usa para verificar citas y para buscar.
   - Se indexan CSV, TSV, XLSX, XLS, DOCX, PDF y cualquier archivo de texto o código (se reconoce por su contenido, no por la extensión).
   - Los formatos binarios se cargan en `run_python` con su lector, que la lista de archivos le indica al agente: R (`.rda`/`.rds`, sin R), Parquet/Feather, Stata, SPSS, SAS, MATLAB, HDF5/netCDF, NumPy y archivos comprimidos.
   - Si el PDF es un escaneo sin texto, el agente lo lee en el PDF adjunto y cita la página.
2. **Verificación con herramientas.** El agente solo puede tocar la carpeta del paper, con cuatro herramientas: `list_files`, `read_file`, `search` y `run_python`.
   - `run_python` corre en otro proceso, sobre una copia temporal, con tiempo límite y sin variables secretas.
   - Un *audit hook* de Python bloquea la red, los subprocesos y los archivos de usuario fuera de la copia.
   - Cada ejecución se guarda (código + salida) como evidencia citable.
3. **Dossier.** El dossier vuelve como JSON con un esquema fijo y se valida en código.
4. **Guardias deterministas.**
   - Una cita cuyo texto no aparece en la página, línea o corrida indicada se descarta.
   - Un veredicto sin citas válidas pasa a *Cannot be assessed*.
   - Un "Verified" o "Contradicted" sin un análisis o archivo de datos citado pasa a *Impossible to assess*.
   - Si no hay datos, el sistema no inventa.
   - **Chequeo estadístico sin datos** (`src/statcheck.py`, la idea de *statcheck*): recalcula el p-valor de cada t, F, χ², r y z reportado, y comprueba que el IC 95 % de cada OR/RR/HR coincida con su p. Tiene en cuenta el redondeo. El agente recibe los que no cuadran, con página y cita, y los comprueba con `run_python`. Sirve en papers de cualquier campo.
5. **Decisión con rúbrica fija.** Seis criterios ordenados, de *Reject* a *Minor*, iguales para todos los papers.
   - Una petición corta, sin herramientas, lee el dossier terminado y nombra el primer criterio que se cumple. **El código** deriva la decisión de ese criterio.
   - La confianza se limita según cuántas afirmaciones centrales se recalcularon de verdad.
   - La falta de datos baja la confianza, no empeora la decisión.
6. **Resumen de la colección.** Se detectan automáticamente archivos idénticos y cohortes o accesiones compartidas. Con eso, el modelo escribe los conflictos, los datos compartidos y la evidencia que falta.

**Papers de cualquier campo:** el prompt no asume un área y pide los métodos de cada campo: coeficientes de regresión, tamaños de efecto, métricas de modelos, magnitudes físicas… El código de los autores en R, MATLAB, Stata o Julia se lee y se re-implementa en Python. Una derivación se comprueba numéricamente con sympy, numpy o scipy. La detección de datos compartidos reconoce repositorios generales (Zenodo, Dryad, figshare, Dataverse, ICPSR, OSF, PDB) y datasets de varios campos.

**Control de gasto:**
- tope duro por paper ($5); el tope por corrida escala con el número de papers, así ninguna colección queda a medias;
- presupuesto opcional entre corridas con un registro de gasto (nuestras corridas usaron `budget_usd=20`);
- reanudación sin pagar dos veces;
- parada automática si un paper falla.

## Evaluación con errores sembrados
Los papers de la competencia no traen respuestas, así que no dicen cuántos errores se le escapan al sistema. Para medirlo, `scripts/make_benchmark.py` genera 4 papers de 4 campos con datos simulados en formatos que la colección no tiene:
- psicología, con SPSS: un p imposible para su t y una media imposible por GRIM;
- economía, con Parquet y código Stata: un efecto reportado al doble de su tabla;
- física, con MATLAB: dígitos traspuestos y un R² inflado;
- clima, con un `.zip` de CSV: un control sin errores, que mide las falsas alarmas.

Los papers no dicen que son de prueba, y la clave de respuestas queda fuera de la carpeta del agente. `scripts/score_benchmark.py` puntúa los dossiers.
**Resultado: 5 de 5 errores encontrados, las 4 decisiones como se esperaban, y el control salió *Accept* (High).** Costó $2.91 y 8.5 min en total, entre $0.51 y $0.87 por paper.
- Leímos a mano las demás cosas que el sistema marcó, y todas son ciertas. Por ejemplo: un participante de 16 años en una muestra de universitarios, o una "Tabla 2" sin Tabla 1. En el control marcó una sola cosa, también cierta: el texto promete código que no está.
- Una corrección a la clave, declarada: para física esperábamos *Major* y el sistema dio *Reject*. La conclusión principal ("los tres resortes cumplen la ley de Hooke") es justamente lo que falla, así que el criterio 1 de la rúbrica también es correcto. Ampliamos la clave después de la corrida; con la original habrían sido 3 de 4 decisiones.

## Falla documentada
**El agente recomendó "Minor revision" para los 5 papers, aunque su propia evidencia pedía más en 3.**
- En Strittmatter, su corrida R1 mostraba que el estadístico central no se reproduce.
- En Cohen documentó que los controles son mucho más jóvenes que los casos (37.2 % vs 3.5 % menores de 40) y que la edad sola da AUC 0.689.
- Aun así, lo llamó "problemas de reporte".

**Causa:** la recomendación era un juicio global sin criterios escritos, anclado en "la dirección del hallazgo se sostiene".

**Corrección:** la rúbrica fija (`src/decision.py`), aplicada a los mismos dossiers sin repetir la investigación ($0.60). La petición de decisión no ve la recomendación original. Con la rúbrica, Cohen, Strittmatter y Parsons pasaron a *Major revision*, cada uno con el criterio citado.

La recomendación original sigue en cada dossier (`agent_recommendation`), así que el cambio se puede auditar.

**Registro completo de fallas** (detalle en el README):

| Falla | Estado |
|---|---|
| Recomendaciones iguales para los 5 papers, en contra de la evidencia | Corregida y verificada: rúbrica fija; 3 de 5 pasaron a Major |
| `400 grammar too large` en la petición final: $2.25 perdidos | Corregida y verificada: la corrida completa siguiente no tuvo errores |
| `401` por usar un token del entorno en vez de la key de la corrida: $0 | Corregida y verificada: solo se usa `ANTHROPIC_API_KEY`, y un 401 detiene la corrida |
| 2 de 32 análisis con errores en el código del propio modelo | Corregidos por el agente en el siguiente intento (R6, R12). El error de versión de pandas ahora se previene: el agente recibe las versiones instaladas |
| 3 citas cuyo texto no estaba donde el modelo dijo | Corregida: una cita a la corrida equivocada ahora se mueve a la correcta (Parsons: 107/107, re-verificado gratis sobre la respuesta guardada). Para valores dentro de figuras, el prompt pide citar la leyenda. Ninguna cita falsa llega a un dossier |

## Detalles de ejecución
- **API key:** se lee solo de la variable de entorno `ANTHROPIC_API_KEY` (en Kaggle, *Secrets*). No hay keys en el código, el repo ni este Writeup.
- **Modelo:** Claude Fable 5.2 (`claude-fable-5-2`), API de Anthropic.
  - *Adaptive thinking*, `effort=high`, *prompt caching*, *structured outputs* para la decisión y el resumen.
  - *Server-side fallback* de Anthropic si una petición es rechazada.
  - Ningún otro proveedor. Sin búsqueda web.
- **Alternativa local, sin costo:** Qwen2.5-7B-Instruct (Apache-2.0), 4-bit en GPU T4.
- **Versiones:** Python 3.14.3, `anthropic` 2.17.0, pdfplumber 0.11.11, pandas 3.0.2, numpy 2.4.4, scipy 1.18.1, statsmodels 0.15.0, scikit-learn 1.9.1, openpyxl 3.1.5, xlrd 2.0.2, rdata 1.1.0.
- **Costo y tiempo por paper:** ≈ $2.72 y ≈ 7 min en promedio (rango $1.17–$4.78 y 2.6–15 min).
- **Costo y tiempo por colección (5 papers):** ≈ $13.93 y ≈ 37 min. El detalle por paper está en `outputs/run_details.json`, que genera cada corrida.
- **Tests:** 77 tests. El bucle de Claude se prueba con un cliente falso, sin gastar. Incluyen papers de otras áreas: código MATLAB y Stata, datos Parquet y Stata, archivos comprimidos y PDF escaneados.

## Reglas
- Solo se usa la colección como evidencia: no hay búsqueda web y la red está bloqueada para el código generado.
- La API key va en una variable de entorno o en Kaggle Secrets, nunca en el repo.
- Los datos de la competencia no se publican.
- La salida juzgada no se edita a mano.

## Limitaciones
- Si un paper no trae datos a nivel de participante, sus números clave quedan como *Impossible to assess*. En Meigs, por ejemplo, el estadístico C y los odds ratios ajustados.
- Decidir qué es "central" y si un diseño "puede sesgar" sigue siendo un juicio del modelo, aunque ahora está acotado por una rúbrica escrita y auditable.
- El texto extraído del PDF no contiene las etiquetas dentro de las figuras. Las citas a esas etiquetas se descartan, aunque el modelo sí ve la figura.
- El código de los autores en otros lenguajes (R, MATLAB, Stata) no se ejecuta: se re-implementa en Python, así que una diferencia puede venir de esa traducción. El dossier muestra el código de cada corrida para revisarlo.
- En un PDF escaneado, las citas a sus páginas se aceptan sin comprobar el texto, marcadas como tales.
- El chequeo estadístico solo reconoce resultados en formato estándar (estilo APA, o razón con IC 95 %). Un estadístico escrito de otra forma queda para el agente.
- El benchmark es pequeño (4 papers, 5 errores) y sintético: mide errores numéricos, no fallas de diseño.

## Créditos y divulgación
- **Dependencias:** anthropic (MIT), pdfplumber (MIT), pandas, numpy, scipy, scikit-learn, statsmodels y sympy (BSD), openpyxl (MIT), xlrd (BSD), rdata (MIT), pyarrow y pyreadstat (Apache-2.0), h5py (BSD), Qwen2.5-7B-Instruct (Apache-2.0).
- **Experimento previo, que no forma parte del sistema evaluado:** un rastreador afirmación→evidencia probado en SciFact (Wadden et al., 2020) con modelos NLI DeBERTa-v3 (MoritzLaurer), bge-small y un reranker MiniLM. De ese trabajo, el sistema solo usa el buscador BM25 propio.
