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
NUMBERED_RE = re.compile(r"^(\d{1,2})\s*(?:[.)](?!\d)\s*-?|-)\s*(?=[a-z¿(])", re.IGNORECASE)
SECTION_RE = re.compile(
    r"^(?:problemas|ejercicios|preguntas|cuestiones|teoria|problems|exercises|questions|theory)\b",
    re.IGNORECASE,
)

POINTS_WORD = r"(?:puntos?|ptos?\.?|pts?\.?|points?|marks?)"
POINTS_BRACKET_RE = re.compile(
    r"[(\[]\s*(\d+(?:[.,]\d+)?)\s*(?:" + POINTS_WORD + r"|p\.?)\s*[)\]]", re.IGNORECASE
)
POINTS_FREE_RE = re.compile(r"(\d+(?:[.,]\d+)?)\s*" + POINTS_WORD + r"(?![a-z])", re.IGNORECASE)
POINTS_OCR_RE = re.compile(r"(\d+(?:[.,]\d+)?)\s*[pd]u[a-z]{2,4}s?\s*$", re.IGNORECASE | re.MULTILINE)

OCR_DIGITS = str.maketrans({"l": "1", "I": "1", "L": "1", "|": "1", "o": "0", "O": "0"})


@dataclass
class Exercise:
    ordinal: int
    number: int | None
    label: str
    text: str
    points: float | None
    weight: float = 0.0


def split_exercises(text: str) -> list[Exercise]:
    lines = text.splitlines()
    headers = find_headers(lines)

    if not headers:
        segments = [(None, "—", text)]
    else:
        segments = []
        for i, (start, num) in enumerate(headers):
            end = headers[i + 1][0] if i + 1 < len(headers) else len(lines)
            segments.append((num, clean_label(lines[start], num), "\n".join(lines[start:end])))

    exercises = [
        Exercise(ordinal=i + 1, number=num, label=label, text=body.strip(), points=detect_points(body))
        for i, (num, label, body) in enumerate(segments)
        if body.strip()
    ]
    assign_weights(exercises)
    return exercises


def quality(exercises: list[Exercise]) -> tuple[bool, int]:
    if not exercises:
        return False, 0
    numbers = [e.number for e in exercises]
    contiguous = len(numbers) >= 2 and numbers == list(range(1, len(numbers) + 1))
    return contiguous, len(numbers) if numbers[0] is not None else 0


def clean_label(line: str, num: int) -> str:
    label = re.split(r"\s*(?:[.·_…-]{3,}|\s(?:\S{1,3}\s){3,})", line.strip(), maxsplit=1)[0][:60]
    if not re.search(r"\d", label):
        return f"#{num} {label}".strip()
    return label


def find_headers(lines: list[str]) -> list[tuple[int, int]]:
    for pattern, needs_blank in ((NAMED_RE, False), (SHORT_RE, False), (NUMBERED_RE, True)):
        headers = scan(lines, pattern, needs_blank)
        if len(headers) >= 2:
            return recover_first(lines, headers)
    return []


def scan(lines: list[str], pattern: re.Pattern, needs_blank: bool) -> list[tuple[int, int]]:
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
        if num is not None and (prev_blank or not needs_blank):
            if num == 1 and headers and not needs_blank:
                headers, last = [], 0
            if (not headers and num <= 2) or (headers and last < num <= last + 2):
                headers.append((i, num))
                last = num
        prev_blank = False
    return headers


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
