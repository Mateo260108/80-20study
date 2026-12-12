import re
from collections import defaultdict

from .index_parser import ParsedIndex
from .text_utils import normalize

FUZZY_MIN_LEN = 6
MIN_TERM_LEN = 3
ACRONYM_RE = re.compile(r"^[A-ZÁÉÍÓÚÑ0-9][A-ZÁÉÍÓÚÑ0-9/\-]{0,5}$")


def is_acronym(term: str) -> bool:
    return bool(ACRONYM_RE.match(term)) and any(c.isalpha() for c in term)


def term_pattern(words: list[str]) -> str:
    return r"\s".join(re.escape(w) + r"(?:e?s)?" for w in words)


def one_substitution(a: str, b: str) -> bool:
    return len(a) == len(b) and sum(x != y for x, y in zip(a, b)) <= 1


def word_matches(term_word: str, token: str) -> bool:
    if token in (term_word, term_word + "s", term_word + "es"):
        return True
    if len(term_word) < FUZZY_MIN_LEN:
        return False
    return any(one_substitution(term_word, token[: len(token) - len(suf)]) for suf in ("", "s", "es") if token.endswith(suf))


class Matcher:
    def __init__(self, index: ParsedIndex):
        self.entries = []
        for topic in index.active_topics():
            for content in topic.contents:
                if content.excluded:
                    continue
                for concept in content.concepts:
                    if concept.excluded:
                        continue
                    acronyms = [t for t in concept.terms if is_acronym(t)]
                    terms = [
                        w for w in (normalize(t).split() for t in concept.terms if not is_acronym(t))
                        if w and len("".join(w)) >= MIN_TERM_LEN
                    ]
                    if not terms and not acronyms:
                        continue
                    regex = None
                    if terms:
                        regex = re.compile(r"(?<![a-z0-9])(?:" + "|".join(term_pattern(w) for w in terms) + r")(?![a-z0-9])")
                    acronym_re = None
                    if acronyms:
                        acronym_re = re.compile(r"(?<![\w])(?:" + "|".join(re.escape(a) for a in acronyms) + r")(?![\w])")
                    fuzzy = [w for w in terms if any(len(x) >= FUZZY_MIN_LEN for x in w)]
                    self.entries.append((concept.id, regex, acronym_re, fuzzy))
        self.word_cache: dict[tuple[str, str], bool] = {}

    def match(self, text: str) -> dict[str, str]:
        norm = normalize(text)
        tokens = norm.split()
        by_length = defaultdict(set)
        for token in set(tokens):
            by_length[len(token)].add(token)
        found = {}
        for concept_id, regex, acronym_re, fuzzy in self.entries:
            m = (regex and regex.search(norm)) or (acronym_re and acronym_re.search(text))
            if m:
                found[concept_id] = m.group(0)
                continue
            for words in fuzzy:
                hit = self.fuzzy_find(words, tokens, by_length)
                if hit:
                    found[concept_id] = f"~{hit}"
                    break
        return found

    def similar_tokens(self, word: str, by_length: dict[int, set[str]]) -> set[str]:
        out = set()
        for length in range(len(word), len(word) + 3):
            for token in by_length.get(length, ()):
                key = (word, token)
                if key not in self.word_cache:
                    self.word_cache[key] = word_matches(word, token)
                if self.word_cache[key]:
                    out.add(token)
        return out

    def fuzzy_find(self, words: list[str], tokens: list[str], by_length: dict[int, set[str]]) -> str | None:
        candidates = [self.similar_tokens(w, by_length) for w in words]
        if not all(candidates):
            return None
        n = len(words)
        for i in range(len(tokens) - n + 1):
            if all(tokens[i + j] in candidates[j] for j in range(n)):
                return " ".join(tokens[i:i + n])
        return None
