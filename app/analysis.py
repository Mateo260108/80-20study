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


def level_items(index: ParsedIndex, level: str) -> tuple[list[dict], dict[str, str]]:
    items, concept_to_item = [], {}
    for topic in index.active_topics():
        contents = [c for c in topic.contents if not c.excluded]
        if level == "topic":
            items.append({
                "id": f"T{topic.code}", "code": topic.code, "title": topic.title, "parent": topic.block,
                "hours": max(1, len(contents)) * config.HOURS_PER_CONTENT,
            })
        for content in contents:
            if level == "content":
                items.append({
                    "id": f"C{content.code}", "code": content.code, "title": content.title,
                    "parent": f"{topic.code} {topic.title}", "hours": config.HOURS_PER_CONTENT,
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


def analyze(subject_id: int, index_text: str, exercises: list[dict], level: str) -> dict:
    index = parse_index(index_text)
    items, concept_to_item = level_items(index, level)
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
        },
    }


def analyze_all(subject_id: int, index_text: str, exercises: list[dict]) -> dict:
    return {level: analyze(subject_id, index_text, exercises, level) for level in LEVELS}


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
