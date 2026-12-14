import argparse
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import config
from app.index_parser import parse_index
from app.matcher import Matcher


def exercises_from_subject(slug: str) -> list[tuple[str, str]]:
    conn = sqlite3.connect(config.DB_PATH)
    rows = conn.execute(
        "SELECT e.filename, x.ordinal, x.text FROM exercises x "
        "JOIN exams e ON e.id = x.exam_id JOIN subjects s ON s.id = e.subject_id "
        "WHERE s.slug = ? ORDER BY e.filename, x.ordinal",
        (slug,),
    ).fetchall()
    return [(f"{Path(name).stem}-{n}", text) for name, n, text in rows]


def exercises_from_folder(folder: Path) -> list[tuple[str, str]]:
    from app.worker import read_exam

    out = []
    for path in sorted(p for p in folder.iterdir() if p.suffix.lower() in config.EXAM_EXTENSIONS):
        _, _, exercises = read_exam(path)
        out.extend((f"{path.stem}-{e.ordinal}", e.text) for e in exercises)
    return out


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("indice")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--asignatura")
    source.add_argument("--examenes")
    parser.add_argument("--solo-sin-cubrir", action="store_true")
    args = parser.parse_args()

    index = parse_index(Path(args.indice).read_text(encoding="utf-8"))
    for warning in index.warnings:
        print("aviso:", warning)
    matcher = Matcher(index)
    owner = {
        concept.id: content.code
        for topic in index.active_topics()
        for content in topic.contents
        for concept in content.concepts
    }

    exercises = (
        exercises_from_subject(args.asignatura) if args.asignatura else exercises_from_folder(Path(args.examenes))
    )
    uncovered = 0
    hits_per_content: dict[str, int] = {}
    for name, text in exercises:
        by_content: dict[str, list[str]] = {}
        for concept_id, word in matcher.match(text).items():
            by_content.setdefault(owner[concept_id], []).append(word)
        for code in by_content:
            hits_per_content[code] = hits_per_content.get(code, 0) + 1
        if not by_content:
            uncovered += 1
            print(f"{name}  --- SIN CUBRIR ---  {' '.join(text.split())[:120]}")
        elif not args.solo_sin_cubrir:
            print(name, "  ".join(f"{c}:{'|'.join(w)}" for c, w in sorted(by_content.items())))

    unused = [c.code for t in index.active_topics() for c in t.contents if c.code not in hits_per_content]
    print(f"\nsin cubrir: {uncovered} de {len(exercises)}")
    print("contenidos sin ningún acierto:", ", ".join(unused) or "ninguno")


if __name__ == "__main__":
    main()
