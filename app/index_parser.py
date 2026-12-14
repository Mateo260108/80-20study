import re
from dataclasses import asdict, dataclass, field

from .text_utils import normalize

BLOCK_RE = re.compile(r"^#+\s*(.+)$")
CONCEPT_RE = re.compile(r"^[-–—•·]\s*(\*)?\s*(.+)$")
CONTENT_RE = re.compile(r"^(\d+)\.(\d+)\s*(\*)?\s*\.?\s+(\S.*)$")
TOPIC_RE = re.compile(r"^(\d+)\s*(\*)?\s*\.?\s+(\S.*)$")
REQUIRES_RE = re.compile(r"\s*\[\s*(?:requiere|requieren|requires|require|needs)\s*:\s*([^\]]*)\]\s*$", re.IGNORECASE)
TOPIC_REF_RE = re.compile(r"^(\d+)\.?$")
CONTENT_REF_RE = re.compile(r"^(\d+)\.(\d+)$")


@dataclass
class Requirement:
    ref: str
    targets: list[str] = field(default_factory=list)


@dataclass
class Concept:
    id: str
    name: str
    terms: list[str]
    excluded: bool = False
    requires: list[Requirement] = field(default_factory=list)


@dataclass
class Content:
    code: str
    title: str
    excluded: bool = False
    concepts: list[Concept] = field(default_factory=list)
    requires: list[Requirement] = field(default_factory=list)


@dataclass
class Topic:
    code: str
    title: str
    block: str | None
    excluded: bool = False
    contents: list[Content] = field(default_factory=list)
    requires: list[Requirement] = field(default_factory=list)


@dataclass
class ParsedIndex:
    topics: list[Topic]
    warnings: list[dict]

    def active_topics(self) -> list[Topic]:
        return [t for t in self.topics if not t.excluded]

    def counts(self) -> dict:
        contents = [c for t in self.topics for c in t.contents]
        concepts = [k for c in contents for k in c.concepts]
        return {
            "topics": sum(not t.excluded for t in self.topics),
            "contents": sum(not c.excluded for c in contents),
            "concepts": sum(not k.excluded for k in concepts),
            "excluded": sum(t.excluded for t in self.topics)
            + sum(c.excluded for c in contents)
            + sum(k.excluded for k in concepts),
            "requires": sum(len(x.requires) for x in [*self.topics, *contents, *concepts] if not x.excluded),
        }

    def to_dict(self) -> dict:
        return {"topics": [asdict(t) for t in self.topics], "warnings": self.warnings, "counts": self.counts()}


def parse_index(text: str) -> ParsedIndex:
    topics: list[Topic] = []
    by_code: dict[str, Topic] = {}
    content_codes: set[str] = set()
    warnings: list[dict] = []
    block: str | None = None
    topic: Topic | None = None
    content: Content | None = None

    def warn(code: str, lineno: int, line: str) -> None:
        warnings.append({"code": code, "line": lineno, "text": line[:120]})

    pending: list[tuple[list[Requirement], int, str]] = []

    def requirements(refs: str | None, lineno: int, line: str) -> list[Requirement]:
        if refs is None:
            return []
        found = [Requirement(ref=r.strip()) for r in re.split(r"[,;]", refs) if r.strip()]
        pending.append((found, lineno, line))
        return found

    for lineno, raw in enumerate(text.splitlines(), start=1):
        line = raw.strip()
        if not line or line.strip("#") == "":
            continue

        if m := BLOCK_RE.match(line):
            block = m[1].strip()
            continue

        refs = None
        if r := REQUIRES_RE.search(line):
            refs = r[1]
            line = line[:r.start()].rstrip()

        if m := CONCEPT_RE.match(line):
            if content is None:
                warn("concept_without_content", lineno, line)
                continue
            terms = [t.strip() for t in re.split(r"[,;]", m[2]) if t.strip()]
            if not terms:
                continue
            content.concepts.append(Concept(
                id=f"{content.code}#{len(content.concepts) + 1}",
                name=terms[0],
                terms=terms,
                excluded=content.excluded or bool(m[1]),
                requires=requirements(refs, lineno, raw.strip()),
            ))
            continue

        if m := CONTENT_RE.match(line):
            code = f"{int(m[1])}.{int(m[2])}"
            parent = by_code.get(str(int(m[1])))
            if parent is None:
                warn("content_without_topic", lineno, line)
                content = None
                continue
            if code in content_codes:
                warn("duplicate_content", lineno, line)
            content_codes.add(code)
            topic = parent
            content = Content(code=code, title=m[4].strip(), excluded=topic.excluded or bool(m[3]),
                              requires=requirements(refs, lineno, raw.strip()))
            topic.contents.append(content)
            continue

        if m := TOPIC_RE.match(line):
            code = str(int(m[1]))
            if code in by_code:
                warn("duplicate_topic", lineno, line)
            topic = Topic(code=code, title=m[3].strip(), block=block, excluded=bool(m[2]),
                          requires=requirements(refs, lineno, raw.strip()))
            by_code[code] = topic
            topics.append(topic)
            content = None
            continue

        warn("unrecognized", lineno, line)

    resolve_requirements(topics, pending, warn)
    return ParsedIndex(topics=topics, warnings=warnings)


def resolve_requirements(topics: list[Topic], pending: list[tuple[list[Requirement], int, str]], warn) -> None:
    topic_codes = {t.code for t in topics}
    content_codes = {c.code for t in topics for c in t.contents}
    names: tuple[dict[str, list[str]], ...] = ({}, {}, {})
    for topic in topics:
        names[2].setdefault(normalize(topic.title), []).append(f"T{topic.code}")
        for content in topic.contents:
            names[1].setdefault(normalize(content.title), []).append(f"C{content.code}")
            for concept in content.concepts:
                for term in concept.terms:
                    targets = names[0].setdefault(normalize(term), [])
                    if concept.id not in targets:
                        targets.append(concept.id)

    for found, lineno, line in pending:
        for req in found:
            if (m := TOPIC_REF_RE.match(req.ref)) and str(int(m[1])) in topic_codes:
                req.targets = [f"T{int(m[1])}"]
            elif (m := CONTENT_REF_RE.match(req.ref)) and f"{int(m[1])}.{int(m[2])}" in content_codes:
                req.targets = [f"C{int(m[1])}.{int(m[2])}"]
            else:
                key = normalize(req.ref)
                req.targets = next((table[key] for table in names if key in table), [])
            if not req.targets:
                warn("unknown_requirement", lineno, f"{req.ref} · {line}")
