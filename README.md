# ES - Acerca del proyecto

Este proyecto surge como necesidad de optimizar mis propios estudios. Vi que además era una buena oportunidad para añadir algo a la comunidad, y es por esto por lo que lo subo. 

Todo el material usado por cada individuo debe contar con la expresa autorización del emisor.

## Qué hace

1. Subes una carpeta con exámenes de una asignatura (PDF escaneados, imágenes o .txt) y su índice.
2. Los exámenes se leen con OCR y se separan en ejercicios ("Ejercicio 1", "Problema 2", "P3", "Question 4", "1.", "2)"...).
3. En cada ejercicio se buscan los conceptos del índice. Cada tema, contenido o concepto cuenta **como máximo una vez por ejercicio**.
4. Si el examen indica la puntuación ("(2,5 puntos)", "[3 pts]"...) cada ejercicio pesa según sus puntos. Si no, todos los ejercicios pesan lo mismo. Cada examen pesa lo mismo que los demás.
5. La interfaz muestra una gráfica de Pareto (de más a menos frecuente, con la curva acumulada) y dos deslizadores enlazados:
   - **Contenido a estudiar**: qué porcentaje del temario estudias y cuántas horas supone (≈ 1 h por contenido).
   - **Resultado esperado**: qué parte de lo preguntado en exámenes anteriores cubre esa selección.
6. El botón "Ver qué estudiar" lista los elementos por orden de prioridad.

Es una predicción a partir de exámenes anteriores: **no garantiza nada**.

## Formato del índice

```
1. Tema                        (también vale "1 Tema")
  1.1 Contenido
    - concepto, sinónimo, otro sinónimo
    - otro concepto
```

- Los sinónimos se separan con comas. Cualquiera de ellos cuenta como una aparición del concepto.
- Las siglas en mayúsculas (`MRUA`, `SI`) solo cuentan si aparecen tal cual en el examen, para no confundir `SI` con "si" o `MAS` con "más".
- Los términos de menos de 3 letras en minúscula (`i`, `j`, `k`) se ignoran.
- **Excluir del cálculo:** un asterisco deja fuera lo que no es relevante. `1*.` excluye el tema entero, `2.6*` un contenido y `-*` un concepto.

Hay un ejemplo en [docs/indice_ejemplo.txt](docs/indice_ejemplo.txt). Las líneas que no siguen el formato se ignoran y aparecen como avisos en la interfaz.

## Lectura de exámenes

- Los PDF escaneados se leen con Tesseract. Si el PDF trae una capa de texto hecha por otro OCR (por ejemplo OCRmyPDF), se ignora y se vuelve a leer, porque suele ser peor.
- Si los ejercicios detectados no siguen una numeración correlativa (1, 2, 3...), el examen se vuelve a leer a 200 y 400 ppp y se queda la mejor lectura.
- Si cambias el código de lectura, el botón "Volver a leer exámenes" repite el proceso para una asignatura ya creada.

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
