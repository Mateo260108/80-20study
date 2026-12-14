import re
from dataclasses import dataclass

from .text_utils import strip_accents

NAMED_RE = re.compile(
    r"^(?:ejercicio|ejer\.|problema|prob\.|pregunta|cuestion|actividad|tarea|"
    r"exercise|problem|question|task)\s*(?:n\s*[o°º]\s*\.?\s*)?([0-9lIL|oO]{1,2})(?![a-z0-9])",
    re.IGNORECASE,
)
SHORT_RE = re.compile(
    r"^[pq]\s?[.\-–_]?\s?([0-9lIL|oO]{1,2})(?:\s*[:.)\-–]|\s+(?=[a-z]))(?!\s*=)", re.IGNORECASE
)
NUMBERED_RE = re.compile(r"^(\d{1,2})\s*(?:[.)](?!\d)\s*-?\.?|-)\s*(?=[a-z¿(])", re.IGNORECASE)
SECTION_RE = re.compile(
    r"^(?:problemas|ejercicios|preguntas|cuestiones|teoria|problems|exercises|questions|theory)\b",
    re.IGNORECASE,
)
SUBPART_LABEL = r"[a-h]|i{1,3}|iv|vi?"
SUBPART_RE = re.compile(
    r"^(?:\(\s*(" + SUBPART_LABEL + r")\s*\)|(" + SUBPART_LABEL + r")\s*(?:\)|\.-|\.(?!\w)|\s-\s))",
    re.IGNORECASE,
)
ALTERNATIVE_RE = re.compile(r"^(\d{1,2})\.(\d{1,2})\s*\.?\s*[-)]?\s+(?=\S)")
CHOICE_RE = re.compile(
    r"\b(?:a elegir|elegir|elija|escoja|escoger|opcion|uno de los|una de las|choose|either|one of the)\b",
    re.IGNORECASE,
)
LEADER_RE = re.compile(r"\s*(?:[.·_…]{3,}|(?:\s+[ceosnaurmiw0.]{1,12}){4,}(?=\s|$))")
TRAILER_RE = re.compile(r"^(?:considere|datos?|nota|tome|use|utilice|consider|data|note|given)\b", re.IGNORECASE)
BULLET_RE = re.compile(r"^[=•*·>»\-–]")
SENTENCE_END_RE = re.compile(r"[.?!:]\s*$")

POINTS_WORD = r"(?:puntos?|ptos?\.?|pts?\.?|points?|marks?)"
POINTS_BRACKET_RE = re.compile(
    r"[(\[]\s*(\d+(?:[.,]\d+)?)\s*(?:" + POINTS_WORD + r"|p\.?)\s*[)\]]", re.IGNORECASE
)
POINTS_FREE_RE = re.compile(r"(\d+(?:[.,]\d+)?)\s*" + POINTS_WORD + r"(?![a-z])", re.IGNORECASE)
POINTS_OCR_RE = re.compile(r"(\d+(?:[.,]\d+)?)\s*[pd]u[a-z]{2,4}s?\s*$", re.IGNORECASE | re.MULTILINE)
POINTS_NEAR_START = 40

OCR_DIGITS = str.maketrans({"l": "1", "I": "1", "L": "1", "|": "1", "o": "0", "O": "0"})


@dataclass
class Exercise:
    ordinal: int
    number: int | None
    label: str
    text: str
    points: float | None
    weight: float = 0.0
    numbered: bool = False


@dataclass
class Segment:
    number: int | None
    label: str
    text: str
    points: float | None = None


def split_exercises(text: str) -> list[Exercise]:
    lines = text.splitlines()
    headers, numbered = find_headers(lines)

    if not headers:
        segments = [Segment(None, "—", text)]
    else:
        segments = []
        for i, (start, num) in enumerate(headers):
            end = headers[i + 1][0] if i + 1 < len(headers) else len(lines)
            segment = Segment(num, clean_label(lines[start], num), "\n".join(lines[start:end]))
            segments.extend(split_alternatives(segment) if numbered else [segment])

    exercises = [
        Exercise(
            ordinal=i + 1,
            number=s.number,
            label=s.label,
            text=s.text.strip(),
            points=s.points if s.points is not None else detect_points(s.text),
            numbered=numbered,
        )
        for i, s in enumerate(s for s in segments if s.text.strip())
    ]
    assign_weights(exercises)
    return exercises


def quality(exercises: list[Exercise]) -> tuple[bool, int]:
    if not exercises or exercises[0].number is None:
        return False, 0
    if not exercises[0].numbered:
        return False, len(exercises)
    numbers = list(dict.fromkeys(e.number for e in exercises))
    contiguous = len(numbers) >= 2 and numbers == list(range(1, len(numbers) + 1))
    return contiguous, len(numbers)


def clean_label(line: str, num: int) -> str:
    label = LEADER_RE.split(line.strip(), maxsplit=1)[0][:60]
    if not re.search(r"\d", label):
        return f"#{num} {label}".strip()
    return label


def find_headers(lines: list[str]) -> tuple[list[tuple[int, int]], bool]:
    for pattern, strong in ((NAMED_RE, True), (SHORT_RE, True), (NUMBERED_RE, False)):
        headers = scan(lines, pattern, strong)
        if len(headers) >= 2:
            return merge_points(lines, recover_first(lines, headers)), True
    for finder in (points_headers, subpart_headers):
        starts = finder(lines)
        if len(starts) >= 2:
            return [(start, n) for n, start in enumerate(starts, start=1)], False
    return [], False


def scan(lines: list[str], pattern: re.Pattern, strong: bool) -> list[tuple[int, int]]:
    headers: list[tuple[int, int]] = []
    last = 0
    prev_blank = True
    for i, raw in enumerate(lines):
        line = strip_accents(raw.strip())
        if not line:
            prev_blank = True
            continue
        m = pattern.match(line)
        num = header_number(m[1]) if m else None
        if num is not None and (strong or prev_blank or starts_statement(line[m.end():])):
            if num == 1 and headers and strong:
                headers, last = [], 0
            if (not headers and num <= 2) or (headers and last < num <= last + 2):
                headers.append((i, num))
                last = num
        prev_blank = False
    return headers


def starts_statement(rest: str) -> bool:
    rest = rest.lstrip()
    return bool(rest) and (rest[0].isupper() or rest[0] in "¿(")


def recover_first(lines: list[str], headers: list[tuple[int, int]]) -> list[tuple[int, int]]:
    first_line, first_num = headers[0]
    if first_num != 2:
        return headers
    for j in range(first_line - 1, -1, -1):
        if SECTION_RE.match(strip_accents(lines[j].strip())):
            for k in range(j + 1, first_line):
                if lines[k].strip():
                    return [(k, 1)] + headers
            break
    return headers


def merge_points(lines: list[str], headers: list[tuple[int, int]]) -> list[tuple[int, int]]:
    header_lines = {i for i, _ in headers}
    candidates = set(points_headers(lines))
    starts = []
    current_points = None
    for i, raw in enumerate(lines):
        if i < headers[0][0]:
            continue
        line = strip_accents(raw.strip())
        if i in header_lines:
            starts.append(i)
            current_points = first_points(line)
            continue
        if not line or SUBPART_RE.match(line):
            continue
        value = first_points(line)
        if value is None:
            continue
        if current_points is None:
            current_points = value
        elif i in candidates and value >= current_points and not BULLET_RE.match(line):
            starts.append(i)
            current_points = value
    if len(starts) == len(headers):
        return headers
    return [(i, n) for n, i in enumerate(starts, start=1)]


def first_points(line: str) -> float | None:
    m = POINTS_BRACKET_RE.search(line) or POINTS_FREE_RE.search(line)
    return float(m[1].replace(",", ".")) if m else None


def points_headers(lines: list[str]) -> list[int]:
    starts = []
    for i, raw in enumerate(lines):
        line = strip_accents(raw.strip())
        if not line or SUBPART_RE.match(line):
            continue
        m = POINTS_BRACKET_RE.search(line) or POINTS_FREE_RE.search(line)
        if m and m.start() <= POINTS_NEAR_START:
            starts.append(i)
    return starts


def subpart_headers(lines: list[str]) -> list[int]:
    starts: list[int] = []
    seen_subparts = False
    paragraph_candidate = sentence_candidate = None
    label_only = False
    prev_blank = True
    prev_line = ""
    for i, raw in enumerate(lines):
        line = strip_accents(raw.strip())
        if not line:
            prev_blank = True
            continue
        m = SUBPART_RE.match(line)
        if m:
            label = (m[1] or m[2]).lower()
            if label in ("a", "i"):
                if not seen_subparts:
                    starts.append(paragraph_start(lines, i))
                elif paragraph_candidate is not None or sentence_candidate is not None:
                    starts.append(paragraph_candidate if paragraph_candidate is not None else sentence_candidate)
            seen_subparts = True
            paragraph_candidate = sentence_candidate = None
            label_only = not line[m.end():].strip()
        elif seen_subparts:
            if label_only:
                label_only = False
            elif TRAILER_RE.match(line):
                pass
            elif prev_blank and paragraph_candidate is None:
                paragraph_candidate = i
            elif SENTENCE_END_RE.search(prev_line) and sentence_candidate is None and starts_statement(line):
                sentence_candidate = i
        prev_line = line
        prev_blank = False
    return sorted(set(starts))


def paragraph_start(lines: list[str], i: int) -> int:
    j = i - 1
    while j >= 0 and not lines[j].strip():
        j -= 1
    if j < 0:
        return i
    while j > 0 and lines[j - 1].strip():
        j -= 1
    return j


def split_alternatives(segment: Segment) -> list[Segment]:
    lines = segment.text.splitlines()
    alternatives = []
    for i, raw in enumerate(lines[1:], start=1):
        m = ALTERNATIVE_RE.match(strip_accents(raw.strip()))
        if m and int(m[1]) == segment.number:
            alternatives.append((i, int(m[2])))
    if len({k for _, k in alternatives}) < 2:
        return [segment]
    intro = "\n".join(lines[: alternatives[0][0]])
    if not CHOICE_RE.search(strip_accents(intro)):
        return [segment]
    points = detect_points(intro)
    out = []
    for n, (start, k) in enumerate(alternatives):
        end = alternatives[n + 1][0] if n + 1 < len(alternatives) else len(lines)
        body = "\n".join(lines[start:end])
        own = detect_points(body)
        out.append(Segment(segment.number, clean_label(lines[start], segment.number), body, own or points))
    return out


def header_number(raw: str) -> int | None:
    digits = raw.translate(OCR_DIGITS)
    return int(digits) if digits.isdigit() else None


def detect_points(body: str) -> float | None:
    head = "\n".join(body.splitlines()[:4])
    for source in (head, body):
        values = points_in(source)
        if values:
            total = values[0] if source is head else sum(values)
            return total if 0 < total <= 100 else None
    return None


def points_in(text: str) -> list[float]:
    found = POINTS_BRACKET_RE.findall(text) or POINTS_FREE_RE.findall(text) or POINTS_OCR_RE.findall(text)
    return [float(v.replace(",", ".")) for v in found]


def assign_weights(exercises: list[Exercise]) -> None:
    if not exercises:
        return
    known = [e.points for e in exercises if e.points]
    if known:
        fallback = sum(known) / len(known)
        raw = [e.points or fallback for e in exercises]
    else:
        raw = [1.0] * len(exercises)
    total = sum(raw)
    for exercise, value in zip(exercises, raw):
        exercise.weight = value / total
