# ES - Acerca del proyecto

Este proyecto surge como necesidad de optimizar mis propios estudios. Vi que además era una buena oportunidad para añadir algo a la comunidad, y es por esto por lo que lo subo. 

Todo el material usado por cada individuo debe contar con la expresa autorización del emisor.

## Qué hace

1. Subes una carpeta con exámenes de una asignatura (PDF escaneados, imágenes o .txt) y su índice, y opcionalmente indicas los créditos ECTS de la asignatura.
2. Los exámenes se leen con OCR y se separan en ejercicios ("Ejercicio 1", "Problema 2", "P3", "Question 4", "1.", "2)"...).
3. En cada ejercicio se buscan los conceptos del índice. Cada tema, contenido o concepto cuenta **como máximo una vez por ejercicio**.
4. Si el examen indica la puntuación ("(2,5 puntos)", "[3 pts]"...) cada ejercicio pesa según sus puntos. Si no, todos los ejercicios pesan lo mismo. Cada examen pesa lo mismo que los demás.
5. La interfaz muestra una gráfica de Pareto (de más a menos frecuente, con la curva acumulada) y dos deslizadores enlazados:
   - **Contenido a estudiar**: qué porcentaje del temario estudias y cuántas horas supone. Las horas totales son ECTS × 25 h y se reparten a partes iguales entre los contenidos activos del índice (un tema suma las horas de sus contenidos). Si la asignatura no tiene ECTS se cuenta 1 h por contenido. Los ECTS se pueden añadir o cambiar después con "Cambiar ECTS".
   - **Resultado esperado**: qué parte de lo preguntado en exámenes anteriores cubre esa selección.
6. El botón "Ver qué estudiar" lista los elementos por orden de prioridad. Si el índice tiene prerrequisitos, cada elemento va precedido de lo que hace falta saber antes (marcado como "base", con barras discontinuas en la gráfica), y las horas y el porcentaje de temario los incluyen.
7. El botón "Descargar índice" descarga un índice reducido con lo seleccionado en los deslizadores, en el orden del temario y con el mismo formato que el índice original. Según el nivel elegido, incluye temas completos, contenidos con sus conceptos o solo los conceptos elegidos. Se puede volver a cargar en la app.

Es una predicción a partir de exámenes anteriores: **no garantiza nada**.

## Formato del índice

```
1. Tema                        (también vale "1 Tema")
  1.1 Contenido
    - concepto, sinónimo, otro sinónimo
    - otro concepto
  1.2 Otro contenido [requiere: 1.1]
    - concepto con prerrequisitos [requiere: otro concepto, 2]
```

- Los sinónimos se separan con comas. Cualquiera de ellos cuenta como una aparición del concepto.
- Las siglas en mayúsculas (`MRUA`, `SI`) solo cuentan si aparecen tal cual en el examen, para no confundir `SI` con "si" o `MAS` con "más".
- Los términos de menos de 3 letras en minúscula (`i`, `j`, `k`) se ignoran.
- **Excluir del cálculo:** un asterisco deja fuera lo que no es relevante. `1*.` excluye el tema entero, `2.6*` un contenido y `-*` un concepto.
- **Prerrequisitos:** al final de cualquier tema, contenido o concepto se puede añadir `[requiere: …]` con lo que hay que saber antes, separado por comas. Cada referencia puede ser un tema (`2`), un contenido (`2.1`) o el nombre de un concepto o de un título tal como está escrito en el índice (`regla de la cadena`). Lo que pide un contenido o un tema vale para todos sus conceptos. Al ordenar, la app coloca cada prerrequisito justo antes del primer elemento que lo necesita: el orden pasa a ser un orden de estudio, y las horas reflejan lo que de verdad hay que estudiar. No cambia qué conceptos se encuentran en los ejercicios. Las referencias que no existen salen como avisos; las que apuntan a algo excluido se ignoran. Si hay ciclos no se rompe nada: cada elemento aparece una sola vez.

Hay un ejemplo en [docs/indice_ejemplo.txt](docs/indice_ejemplo.txt). Las líneas que no siguen el formato se ignoran y aparecen como avisos en la interfaz.

## Lectura de exámenes

- Los PDF escaneados se leen con Tesseract. Si el PDF trae una capa de texto hecha por otro OCR (por ejemplo OCRmyPDF), se ignora y se vuelve a leer, porque suele ser peor.
- Si los ejercicios detectados no siguen una numeración correlativa (1, 2, 3...), el examen se vuelve a leer con otras escalas y suavizado, y se queda la mejor lectura.
- El botón "Volver a leer exámenes" repite el proceso para una asignatura ya creada.

### Cómo se separan los ejercicios

Se prueban estas señales en orden y se usa la primera que encuentre al menos 2 ejercicios:

| # | Señal | Ejemplos |
|---|---|---|
| 1 | Cabecera con nombre | `Ejercicio 3`, `PROBLEMA 2`, `Pregunta 1.`, `Cuestión nº 4`, `Question 5` |
| 2 | Código corto | `P1`, `P-2:`, `Q4)` |
| 3 | Numeración simple | `1.`, `2)`, `3.-` seguido de texto en mayúscula, `¿` o `(`, o tras una línea en blanco |
| 4 | Indicador de puntos al inicio de la línea | `(1 PUNTO) Calcule…`, `2,5 puntos - Defina…` |
| 5 | Reinicio de apartados | enunciado sin numerar + `a)`, `b)`…, y otra vez enunciado + `a)` |
| 6 | Ninguna | todo el examen es un ejercicio |

Reglas comunes:
- La numeración tiene que ser correlativa. Se tolera que falte un número, porque el OCR a veces se come uno.
- Si la numeración vuelve a empezar en 1 (por ejemplo, tras una tabla de puntuaciones en la portada), se descarta lo anterior.
- **Manda el total del ejercicio:** los puntos de los apartados (`a) (1 punto)`) nunca separan ejercicios. Con numeración (señales 1–3), una línea que empieza con puntos solo abre un ejercicio nuevo si el actual ya tiene sus puntos y el valor no es menor. Así se recuperan preguntas cuyo número se ha comido el OCR.
- **Temas a elegir:** si un ejercicio dice "a elegir" u "opción" y se divide en `3.1`, `3.2`, cada alternativa cuenta como un ejercicio con los puntos del original, igual que "Opción A / Opción B". Si no hay elección, `3.1`, `3.2` se tratan como apartados.
- Las líneas que empiezan por `Considere`, `Datos` o `Nota` cierran el ejercicio anterior y no abren uno nuevo.

## Instalación

Programas del sistema (en el `PATH`):
- [Tesseract OCR](https://github.com/UB-Mannheim/tesseract/wiki) con los idiomas `spa` y `eng`.
- [Poppler](https://github.com/oschwartz10612/poppler-windows/releases) (`pdftoppm`, `pdftotext`).

```
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python main.py
```

Se abre solo en el navegador (http://127.0.0.1:8000). Para que no se abra, pon `OPEN_BROWSER=0` en `.env`.

Variables opcionales en `.env`: `TESSERACT_CMD`, `POPPLER_PATH`, `OCR_LANG` (por defecto `spa+eng`), `OCR_DPI`, `PORT`.

### Fuente

La interfaz usa **Die Grotesk** (Klim Type Foundry), que es una fuente comercial y no se incluye. Si la tienes instalada se usa sola; si no, copia `DieGrotesk-Regular.woff2`, `DieGrotesk-Medium.woff2` y `DieGrotesk-Bold.woff2` en `frontend/fonts/`. Sin ella se usa la fuente del sistema.

## Estructura del proyecto

```
main.py               arranca el servidor
app/
  server.py           API (FastAPI) y servidor del frontend
  index_parser.py     lectura del índice (temas → contenidos → conceptos)
  ocr.py              texto de PDF/imagen (pdftotext o Tesseract)
  exam_parser.py      separación en ejercicios y puntuaciones
  matcher.py          búsqueda de conceptos en cada ejercicio
  analysis.py         cálculo 80/20
  worker.py           cola de OCR en segundo plano
  db.py               SQLite
frontend/             interfaz (HTML, CSS y JS sin compilación)
subjects/             datos locales (no se suben a git)
  app.db
  <asignatura>/
    indice.txt
    examenes/
```
