import logging
import queue
import threading

from . import config, db
from .exam_parser import quality, split_exercises
from .ocr import extract_text

log = logging.getLogger("80-20study.worker")
jobs: "queue.Queue[int]" = queue.Queue()
started = False

RETRY_ATTEMPTS = ((2.0, True), (3.0, True), (1.5, True), (2.0, False), (0.67, False))


def start() -> None:
    global started
    if started:
        return
    started = True
    threading.Thread(target=run, daemon=True, name="ocr-worker").start()
    for row in db.query("SELECT id FROM exams WHERE status IN ('pending', 'processing') ORDER BY id"):
        jobs.put(row["id"])


def enqueue(exam_id: int) -> None:
    jobs.put(exam_id)


def run() -> None:
    while True:
        exam_id = jobs.get()
        try:
            process(exam_id)
        except Exception as exc:
            log.exception("Error procesando el examen %s", exam_id)
            with db.tx() as conn:
                conn.execute("UPDATE exams SET status='error', error=? WHERE id=?", (str(exc)[:500], exam_id))


def read_exam(path) -> tuple[str, str, list]:
    text, method = extract_text(path)
    exercises = split_exercises(text)
    if method != "ocr" or quality(exercises)[0]:
        return text, method, exercises
    best = (quality(exercises), text, exercises)
    for scale, smooth in RETRY_ATTEMPTS:
        alt_text, _ = extract_text(path, scale, smooth)
        alt = split_exercises(alt_text)
        if quality(alt) > best[0]:
            best = (quality(alt), alt_text, alt)
        if best[0][0]:
            break
    return best[1], method, best[2]


def process(exam_id: int) -> None:
    row = db.query_one(
        "SELECT e.filename, s.slug FROM exams e JOIN subjects s ON s.id = e.subject_id WHERE e.id = ?",
        (exam_id,),
    )
    if row is None:
        return
    with db.tx() as conn:
        conn.execute("UPDATE exams SET status='processing', error=NULL WHERE id=?", (exam_id,))

    path = config.SUBJECTS_DIR / row["slug"] / config.EXAMS_DIRNAME / row["filename"]
    text, method, exercises = read_exam(path)

    with db.tx() as conn:
        conn.execute("DELETE FROM exercises WHERE exam_id=?", (exam_id,))
        conn.executemany(
            "INSERT INTO exercises (exam_id, ordinal, label, text, points, weight) VALUES (?, ?, ?, ?, ?, ?)",
            [(exam_id, e.ordinal, e.label, e.text, e.points, e.weight) for e in exercises],
        )
        conn.execute("UPDATE exams SET status='done', method=?, text=? WHERE id=?", (method, text, exam_id))
