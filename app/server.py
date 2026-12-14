import shutil
from contextlib import asynccontextmanager
from pathlib import Path, PurePath

from fastapi import FastAPI, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import PlainTextResponse
from fastapi.staticfiles import StaticFiles

from . import analysis, config, db, worker
from .index_parser import parse_index
from .text_utils import decode_bytes, slugify


@asynccontextmanager
async def lifespan(app: FastAPI):
    db.init()
    worker.start()
    yield


app = FastAPI(title="80/20 Study", lifespan=lifespan)


@app.middleware("http")
async def no_stale_frontend(request, call_next):
    response = await call_next(request)
    if not request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-cache"
    return response


def get_subject_row(subject_id: int) -> dict:
    subject = db.query_one("SELECT * FROM subjects WHERE id=?", (subject_id,))
    if subject is None:
        raise HTTPException(404, "subject_not_found")
    return subject


async def read_index(upload: UploadFile) -> str:
    if Path(upload.filename or "").suffix.lower() not in config.INDEX_EXTENSIONS:
        raise HTTPException(400, "index_bad_extension")
    return decode_bytes(await upload.read())


def safe_name(filename: str, taken: set[str]) -> str:
    name = PurePath(filename.replace("\\", "/")).name.strip() or "examen"
    stem, suffix = Path(name).stem, Path(name).suffix
    candidate, n = name, 2
    while candidate.lower() in taken:
        candidate, n = f"{stem}-{n}{suffix}", n + 1
    taken.add(candidate.lower())
    return candidate


async def store_exams(subject: dict, files: list[UploadFile]) -> tuple[list[int], list[str]]:
    exams_dir = config.SUBJECTS_DIR / subject["slug"] / config.EXAMS_DIRNAME
    exams_dir.mkdir(parents=True, exist_ok=True)
    taken = {p.name.lower() for p in exams_dir.iterdir()}
    created, skipped = [], []
    for upload in files:
        original = upload.filename or ""
        if Path(original).suffix.lower() not in config.EXAM_EXTENSIONS:
            skipped.append(PurePath(original.replace("\\", "/")).name)
            continue
        name = safe_name(original, taken)
        with (exams_dir / name).open("wb") as out:
            shutil.copyfileobj(upload.file, out)
        with db.tx() as conn:
            cur = conn.execute("INSERT INTO exams (subject_id, filename) VALUES (?, ?)", (subject["id"], name))
            created.append(cur.lastrowid)
    for exam_id in created:
        worker.enqueue(exam_id)
    return created, skipped


def clean_ects(value: float | None) -> float | None:
    if value is None:
        return None
    if not 0 < value <= config.MAX_ECTS:
        raise HTTPException(400, "bad_ects")
    return value


def subject_summary(subject: dict) -> dict:
    rows = db.query("SELECT status, COUNT(*) AS n FROM exams WHERE subject_id=? GROUP BY status", (subject["id"],))
    counts = {r["status"]: r["n"] for r in rows}
    return {
        "id": subject["id"],
        "name": subject["name"],
        "slug": subject["slug"],
        "created_at": subject["created_at"],
        "ects": subject["ects"],
        "total_hours": subject["ects"] * config.HOURS_PER_ECTS if subject["ects"] else None,
        "exams": {"total": sum(counts.values()), **{k: counts.get(k, 0) for k in ("pending", "processing", "done", "error")}},
        "index": parse_index(subject["index_text"]).counts(),
    }


def done_exercises(subject_id: int) -> list[dict]:
    return db.query(
        """SELECT x.* FROM exercises x JOIN exams e ON e.id = x.exam_id
           WHERE e.subject_id=? AND e.status='done' ORDER BY e.id, x.ordinal""",
        (subject_id,),
    )


@app.post("/api/index/validate")
async def validate_index(index: UploadFile = File(...)):
    return parse_index(await read_index(index)).to_dict()


@app.get("/api/subjects")
def list_subjects():
    return [subject_summary(s) for s in db.query("SELECT * FROM subjects ORDER BY created_at DESC, id DESC")]


@app.post("/api/subjects")
async def create_subject(
    name: str = Form(...),
    index: UploadFile = File(...),
    exams: list[UploadFile] = File(...),
    ects: float | None = Form(None),
):
    name = name.strip()
    if not name:
        raise HTTPException(400, "name_required")
    ects = clean_ects(ects)
    index_text = await read_index(index)

    base = slug = slugify(name)
    n = 2
    while db.query_one("SELECT 1 FROM subjects WHERE slug=?", (slug,)) or (config.SUBJECTS_DIR / slug).exists():
        slug, n = f"{base}-{n}", n + 1

    folder = config.SUBJECTS_DIR / slug
    folder.mkdir(parents=True)
    (folder / config.INDEX_FILENAME).write_text(index_text, encoding="utf-8")
    with db.tx() as conn:
        cur = conn.execute("INSERT INTO subjects (name, slug, index_text, ects) VALUES (?, ?, ?, ?)", (name, slug, index_text, ects))
        subject_id = cur.lastrowid

    subject = get_subject_row(subject_id)
    created, skipped = await store_exams(subject, exams)
    return {**subject_summary(subject), "skipped": skipped}


@app.get("/api/subjects/{subject_id}")
def get_subject(subject_id: int):
    subject = get_subject_row(subject_id)
    exams = db.query(
        """SELECT e.id, e.filename, e.status, e.method, e.error,
                  (SELECT COUNT(*) FROM exercises x WHERE x.exam_id = e.id) AS exercises
           FROM exams e WHERE e.subject_id=? ORDER BY e.filename""",
        (subject_id,),
    )
    parsed = parse_index(subject["index_text"])
    return {**subject_summary(subject), "exam_list": exams, "index_warnings": parsed.warnings}


@app.put("/api/subjects/{subject_id}/index")
async def replace_index(subject_id: int, index: UploadFile = File(...)):
    subject = get_subject_row(subject_id)
    text = await read_index(index)
    (config.SUBJECTS_DIR / subject["slug"] / config.INDEX_FILENAME).write_text(text, encoding="utf-8")
    with db.tx() as conn:
        conn.execute("UPDATE subjects SET index_text=? WHERE id=?", (text, subject_id))
    analysis.forget(subject_id)
    return get_subject(subject_id)


@app.put("/api/subjects/{subject_id}/ects")
def set_ects(subject_id: int, ects: float | None = Form(None)):
    get_subject_row(subject_id)
    ects = clean_ects(ects)
    with db.tx() as conn:
        conn.execute("UPDATE subjects SET ects=? WHERE id=?", (ects, subject_id))
    return get_subject(subject_id)


@app.post("/api/subjects/{subject_id}/exams")
async def add_exams(subject_id: int, exams: list[UploadFile] = File(...)):
    subject = get_subject_row(subject_id)
    created, skipped = await store_exams(subject, exams)
    return {"created": len(created), "skipped": skipped}


@app.post("/api/subjects/{subject_id}/reprocess")
def reprocess_subject(subject_id: int):
    get_subject_row(subject_id)
    ids = [r["id"] for r in db.query("SELECT id FROM exams WHERE subject_id=?", (subject_id,))]
    with db.tx() as conn:
        conn.execute("UPDATE exams SET status='pending', error=NULL WHERE subject_id=?", (subject_id,))
    for exam_id in ids:
        worker.enqueue(exam_id)
    return {"queued": len(ids)}


@app.post("/api/exams/{exam_id}/retry")
def retry_exam(exam_id: int):
    if db.query_one("SELECT 1 FROM exams WHERE id=?", (exam_id,)) is None:
        raise HTTPException(404, "exam_not_found")
    with db.tx() as conn:
        conn.execute("UPDATE exams SET status='pending', error=NULL WHERE id=?", (exam_id,))
    worker.enqueue(exam_id)
    return {"ok": True}


@app.delete("/api/subjects/{subject_id}")
def delete_subject(subject_id: int):
    subject = get_subject_row(subject_id)
    with db.tx() as conn:
        conn.execute("DELETE FROM subjects WHERE id=?", (subject_id,))
    shutil.rmtree(config.SUBJECTS_DIR / subject["slug"], ignore_errors=True)
    analysis.forget(subject_id)
    return {"ok": True}


@app.get("/api/subjects/{subject_id}/analysis")
def get_analysis(subject_id: int, level: str | None = Query(None)):
    subject = get_subject_row(subject_id)
    exercises = done_exercises(subject_id)
    if level is None:
        return analysis.analyze_all(subject_id, subject["index_text"], exercises, subject["ects"])
    if level not in analysis.LEVELS:
        raise HTTPException(400, "bad_level")
    return analysis.analyze(subject_id, subject["index_text"], exercises, level, subject["ects"])


@app.get("/api/subjects/{subject_id}/reduced-index")
def get_reduced_index(subject_id: int, level: str = Query(...), k: int = Query(..., ge=1), lang: str = Query("es")):
    if level not in analysis.LEVELS:
        raise HTTPException(400, "bad_level")
    subject = get_subject_row(subject_id)
    exercises = done_exercises(subject_id)
    if not exercises:
        raise HTTPException(409, "no_exercises")
    text = analysis.reduced_index(subject_id, subject["index_text"], exercises, level, k, lang)
    suffix = "indice-reducido" if lang == "es" else "reduced-index"
    return PlainTextResponse(
        text,
        media_type="text/plain; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{subject["slug"]}-{suffix}.txt"'},
    )


@app.get("/api/subjects/{subject_id}/exercises")
def get_exercises(subject_id: int):
    subject = get_subject_row(subject_id)
    exams = {e["id"]: e["filename"] for e in db.query("SELECT id, filename FROM exams WHERE subject_id=?", (subject_id,))}
    details = analysis.exercise_details(subject_id, subject["index_text"], done_exercises(subject_id))
    for d in details:
        d["exam"] = exams.get(d["exam_id"])
    return details


app.mount("/", StaticFiles(directory=config.FRONTEND_DIR, html=True), name="frontend")
