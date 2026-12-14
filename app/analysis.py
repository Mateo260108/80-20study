import hashlib
import threading
from collections import defaultdict

from . import config
from .index_parser import ParsedIndex, parse_index
from .matcher import Matcher

LEVELS = ("topic", "content", "concept")

cache: dict[int, tuple[tuple, dict[int, dict[str, str]]]] = {}
cache_lock = threading.Lock()


def exercise_matches(subject_id: int, index_text: str, index: ParsedIndex, exercises: list[dict]) -> dict[int, dict[str, str]]:
    key = (hashlib.sha1(index_text.encode("utf-8")).hexdigest(), tuple(ex["id"] for ex in exercises))
    with cache_lock:
        hit = cache.get(subject_id)
        if hit and hit[0] == key:
            return hit[1]
    matcher = Matcher(index)
    result = {ex["id"]: matcher.match(ex["text"]) for ex in exercises}
    with cache_lock:
        cache[subject_id] = (key, result)
    return result


def forget(subject_id: int) -> None:
    with cache_lock:
        cache.pop(subject_id, None)


def content_units(index: ParsedIndex) -> int:
    return sum(max(1, len([c for c in topic.contents if not c.excluded])) for topic in index.active_topics())


def hours_per_content(index: ParsedIndex, ects: float | None) -> float:
    units = content_units(index)
    if not ects or not units:
        return config.HOURS_PER_CONTENT
    return ects * config.HOURS_PER_ECTS / units


def level_items(index: ParsedIndex, level: str, ects: float | None = None) -> tuple[list[dict], dict[str, str]]:
    items, concept_to_item = [], {}
    per_content = hours_per_content(index, ects)
    for topic in index.active_topics():
        contents = [c for c in topic.contents if not c.excluded]
        if level == "topic":
            items.append({
                "id": f"T{topic.code}", "code": topic.code, "title": topic.title, "parent": topic.block,
                "hours": max(1, len(contents)) * per_content,
            })
        for content in contents:
            if level == "content":
                items.append({
                    "id": f"C{content.code}", "code": content.code, "title": content.title,
                    "parent": f"{topic.code} {topic.title}", "hours": per_content,
                })
            for concept in content.concepts:
                if concept.excluded:
                    continue
                if level == "concept":
                    items.append({
                        "id": concept.id, "code": content.code, "title": concept.name,
                        "parent": f"{content.code} {content.title}", "hours": None,
                    })
                concept_to_item[concept.id] = {
                    "topic": f"T{topic.code}", "content": f"C{content.code}", "concept": concept.id,
                }[level]
    return items, concept_to_item


def concept_targets(index: ParsedIndex) -> dict[str, set[str]]:
    targets: dict[str, set[str]] = {}
    for topic in index.active_topics():
        topic_concepts = set()
        for content in topic.contents:
            ids = {c.id for c in content.concepts if not c.excluded}
            targets[f"C{content.code}"] = ids
            topic_concepts |= ids
            for c in content.concepts:
                if not c.excluded:
                    targets[c.id] = {c.id}
        targets[f"T{topic.code}"] = topic_concepts
    return targets


def item_dependencies(index: ParsedIndex, concept_to_item: dict[str, str]) -> dict[str, set[str]]:
    targets = concept_targets(index)
    deps: dict[str, set[str]] = defaultdict(set)
    for topic in index.active_topics():
        for content in topic.contents:
            for concept in content.concepts:
                if concept.excluded:
                    continue
                item = concept_to_item[concept.id]
                for req in [*topic.requires, *content.requires, *concept.requires]:
                    for target in req.targets:
                        for needed in targets.get(target, ()):
                            other = concept_to_item.get(needed)
                            if other and other != item:
                                deps[item].add(other)
    return deps


def study_order(items: list[dict], deps: dict[str, set[str]]) -> list[dict]:
    by_id = {item["id"]: item for item in items}
    position = {item["id"]: i for i, item in enumerate(items)}
    ordered, seen = [], set()

    def place(item_id: str, needed_by: str | None) -> None:
        if item_id in seen:
            return
        seen.add(item_id)
        for dep in sorted(deps.get(item_id, ()), key=position.__getitem__):
            place(dep, item_id)
        item = by_id[item_id]
        item["needed_by"] = needed_by
        ordered.append(item)

    for item in items:
        place(item["id"], None)
    return ordered


def analyze(subject_id: int, index_text: str, exercises: list[dict], level: str, ects: float | None = None) -> dict:
    index = parse_index(index_text)
    items, concept_to_item = level_items(index, level, ects)
    matches = exercise_matches(subject_id, index_text, index, exercises)

    score = defaultdict(float)
    appearances = defaultdict(int)
    exams_with = defaultdict(set)
    classified_weight = unclassified_weight = 0.0
    classified = 0

    for ex in exercises:
        ids = {concept_to_item[c] for c in matches[ex["id"]] if c in concept_to_item}
        if not ids:
            unclassified_weight += ex["weight"]
            continue
        classified += 1
        classified_weight += ex["weight"]
        for item_id in ids:
            score[item_id] += ex["weight"] / len(ids)
            appearances[item_id] += 1
            exams_with[item_id].add(ex["exam_id"])

    order = {item["id"]: i for i, item in enumerate(items)}
    items.sort(key=lambda it: (-score[it["id"]], -appearances[it["id"]], order[it["id"]]))
    deps = item_dependencies(index, concept_to_item)
    items = study_order(items, deps)
    for item in items:
        item["requires"] = sorted(deps.get(item["id"], ()), key=order.__getitem__)

    cumulative = 0.0
    for rank, item in enumerate(items, start=1):
        share = score[item["id"]] / classified_weight if classified_weight else 0.0
        cumulative += share
        item.update(
            rank=rank,
            share=share,
            cumulative=min(cumulative, 1.0),
            appearances=appearances[item["id"]],
            exams=len(exams_with[item["id"]]),
        )

    exam_ids = {ex["exam_id"] for ex in exercises}
    return {
        "level": level,
        "items": items,
        "stats": {
            "exams": len(exam_ids),
            "exercises": len(exercises),
            "classified_exercises": classified,
            "unclassified_share": unclassified_weight / len(exam_ids) if exam_ids else 0.0,
            "total_hours": sum(i["hours"] or 0 for i in items) if level != "concept" else None,
            "hours_per_content": hours_per_content(index, ects),
            "ects": ects,
        },
    }


def analyze_all(subject_id: int, index_text: str, exercises: list[dict], ects: float | None = None) -> dict:
    return {level: analyze(subject_id, index_text, exercises, level, ects) for level in LEVELS}


def exercise_details(subject_id: int, index_text: str, exercises: list[dict]) -> list[dict]:
    index = parse_index(index_text)
    matches = exercise_matches(subject_id, index_text, index, exercises)
    names = {
        c.id: {"name": c.name, "content": content.code, "topic": topic.code}
        for topic in index.topics for content in topic.contents for c in content.concepts
    }
    return [
        {
            "id": ex["id"], "exam_id": ex["exam_id"], "ordinal": ex["ordinal"], "label": ex["label"],
            "points": ex["points"], "weight": ex["weight"], "text": ex["text"],
            "concepts": [{**names[cid], "id": cid, "match": term} for cid, term in matches[ex["id"]].items()],
        }
        for ex in exercises
    ]


REDUCED_HEADER = {
    "es": "# Índice reducido: {n} {unit} ({input} del temario), cubren el {output} de los ejercicios",
    "en": "# Reduced index: {n} {unit} ({input} of the syllabus), covering {output} of the exercises",
}
REDUCED_UNITS = {
    "es": {"topic": ("tema", "temas"), "content": ("contenido", "contenidos"), "concept": ("concepto", "conceptos")},
    "en": {"topic": ("topic", "topics"), "content": ("content", "contents"), "concept": ("concept", "concepts")},
}

REDUCED_REQUIRES = {"es": "requiere", "en": "requires"}


def percent(value: float) -> str:
    return f"{round(value * 100)} %"


def reduced_index(subject_id: int, index_text: str, exercises: list[dict], level: str, k: int, lang: str) -> str:
    result = analyze(subject_id, index_text, exercises, level)
    items = result["items"]
    k = max(1, min(k, len(items)))
    chosen = {item["id"] for item in items[:k]}
    lang = lang if lang in REDUCED_HEADER else "es"

    lines = [REDUCED_HEADER[lang].format(
        n=k,
        unit=REDUCED_UNITS[lang][level][k != 1],
        input=percent(k / len(items)),
        output=percent(items[k - 1]["cumulative"]),
    )]
    selection = []
    for topic in parse_index(index_text).active_topics():
        contents = []
        for content in topic.contents:
            if content.excluded:
                continue
            concepts = [c for c in content.concepts if not c.excluded]
            if level == "concept":
                concepts = [c for c in concepts if c.id in chosen]
                if not concepts:
                    continue
            elif level == "content" and f"C{content.code}" not in chosen:
                continue
            contents.append((content, concepts))
        if contents and (level != "topic" or f"T{topic.code}" in chosen):
            selection.append((topic, contents))

    present = set()
    for topic, contents in selection:
        present.add(f"T{topic.code}")
        for content, concepts in contents:
            present.add(f"C{content.code}")
            present.update(c.id for c in concepts)

    def suffix(requirements) -> str:
        refs = [r.ref for r in requirements if present.intersection(r.targets)]
        return f" [{REDUCED_REQUIRES[lang]}: {', '.join(refs)}]" if refs else ""

    block = None
    for topic, contents in selection:
        if topic.block and topic.block != block:
            lines += ["", f"# {topic.block}"]
            block = topic.block
        lines += ["", f"{topic.code}. {topic.title}{suffix(topic.requires)}"]
        for content, concepts in contents:
            lines.append(f"  {content.code} {content.title}{suffix(content.requires)}")
            lines += [f"    - {', '.join(c.terms)}{suffix(c.requires)}" for c in concepts]
    return "\n".join(lines) + "\n"
