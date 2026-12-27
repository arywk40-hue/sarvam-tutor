"""Shared pieces for features that write with 105B and check the result."""

import logging
import re
from difflib import SequenceMatcher
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from typing import Literal, TypeVar

from pydantic import BaseModel, ConfigDict, ValidationError

from app.formulas import MATH, mend, readable
from app.pdf import BBox, Page, Passage, passages
from app.sarvam import Sarvam

log = logging.getLogger(__name__)

Language = Literal["en", "hi", "bn", "gu", "kn", "ml", "mr", "od", "pa", "ta", "te"]
TRIES = 3
MIN_CITED_WORDS = 4      # headings and labels cannot support a point
SHORT_PAGE = 150         # words. On slides and handwritten pages a line says little without the lines around it
SUPPORTED = 0.5          # Prism's probability that a passage supports a statement
DEVANAGARI = re.compile(r"[\u0900-\u097f]")
TAG = re.compile(r"</?[a-zA-Z][^>]*>")

LANGUAGE_RULE = {
    "en": "Write everything in simple English.",
    "hi": "Write everything in everyday Hindi in Devanagari script. Keep technical terms in English, "
          "in Latin script, the way Indian students say them.",
}


HIDDEN = re.compile(r"\(\s*(\d+)\s*#\s*\)")
TRANSLATE_CHARS = 900  # Mayura takes 1,000
MARKED = re.compile(r"\[\[(\d+)\]\]\s*(.*?)\s*(?=\[\[|$)", re.S)


def write_in(language: Language) -> str:
    """The other languages are written and checked in English, and only the checked text is translated."""
    return LANGUAGE_RULE["hi" if language == "hi" else "en"]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Source(BaseModel):
    page: int
    quote: str
    boxes: list[BBox]


T = TypeVar("T", bound=Strict)
R = TypeVar("R")


class Rejected(Exception):
    """The reply is unusable. The message is shown to the model on the next try."""


def write(sarvam: Sarvam, system: str, user: str, name: str, schema: dict, draft: type[T],
          accept: Callable[[T], R]) -> R | None:
    """Ask, validate, and retry with the reason. None means every reply was rejected."""
    # Pretty-printed replies sometimes turned into blank lines up to max_tokens, so ask for one line.
    system += (" Lecture notes can hold open questions, guesses and exercises, often marked with question marks. These are not facts: "
               "never state one as true or as an answer.")
    system += " Write the JSON compactly on one line, with no line breaks."
    messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
    convo = messages
    for _ in range(TRIES):
        raw = sarvam.json(convo, name, schema)
        try:
            return accept(draft.model_validate_json(mend(raw)))
        except ValidationError as e:
            problem = "The reply did not match the JSON schema: " + "; ".join(x["msg"] for x in e.errors()[:3])
        except Rejected as e:
            problem = str(e)
        log.info("%s rejected: %s", name, problem)
        convo = [*messages, {"role": "assistant", "content": " ".join(raw.split())[:4000] or "(empty)"},
                 {"role": "user", "content": f"{problem}\nFix this and reply again with JSON only."}]
    return None


def number(pages: list[Page], max_chars: int) -> tuple[dict[int, Passage], str]:
    """Passages that can be cited by number, and the text to show the model."""
    cited: dict[int, Passage] = {}
    lines, size = [], 0
    for page in pages:
        labels: list[str] = []  # a heading or axis label cannot be cited, but the next passage is read together with it
        around = f"\n(The page it is on: {page.text})" if page.words <= SHORT_PAGE and len(page.blocks) > 1 else ""
        for p in passages(page):
            size += len(p.text)
            if size > max_chars:
                return cited, "\n".join(lines)
            if len(p.text.split()) >= MIN_CITED_WORDS:
                cited[len(cited) + 1] = replace(p, context="\n".join([*labels, p.context]) + around)
                labels = []
                lines.append(f"[{len(cited)}] {p.text}")
            else:
                labels.append(p.text)
                lines.append(p.text)
    return cited, "\n".join(lines)


def check_text(texts: list[str]) -> None:
    if not all(re.search(r"\w", t) for t in texts):
        raise Rejected("Fill in every field.")
    if any(TAG.search(MATH.sub("x", t)) for t in texts):
        raise Rejected("Write plain text without HTML tags.")


# Mayura keeps English words in English, and sometimes writes these Hindi ones in English letters too (seen live).
STRAY = {"tab": "तब", "jab": "जब"}


def hindi_words(text: str) -> str:
    return re.sub(r"\b(tab|jab)\b(?=[^.!?\u0964]*[\u0900-\u097f])", lambda m: STRAY[m[1].lower()], text, flags=re.IGNORECASE)


def in_language(sarvam: Sarvam, texts: list[str], language: Language) -> list[str]:
    """105B often slips back into English for some or all of a Hindi reply. Those parts are translated, not thrown away."""
    def fix(text: str) -> str:
        # A short item may be only a technical term, such as "learning rate", which stays in English.
        if language == "en" or DEVANAGARI.search(text) or len(text.split()) <= 3:
            return text.strip()
        return hindi_words(sarvam.translate(text, "en-IN", "hi-IN").strip())
    if language not in LANGUAGE_RULE:
        return translate_all(sarvam, texts, language)
    return [fix(t) for t in texts]


def keep_formulas(texts: list[str], job: Callable[[list[str]], list[str]]) -> list[str]:
    """Translate around formulas: each one waits outside as (1), (2) and comes back in its place. If the translation lost
    one, that text is translated again with its formulas as plain symbols."""
    found = [[m[0] for m in MATH.finditer(t)] for t in texts]
    def hide(text: str) -> str:
        n = iter(range(1, 100))
        return readable(MATH.sub(lambda _: f"({next(n)}#)", text))
    out = job([hide(t) for t in texts])
    lost = [i for i, f in enumerate(found) if sorted(HIDDEN.findall(out[i])) != sorted(str(n + 1) for n in range(len(f)))]
    again = dict(zip(lost, job([readable(texts[i]) for i in lost]), strict=True)) if lost else {}
    return [again[i] if i in again else HIDDEN.sub(lambda m: found[i][int(m[1]) - 1], t) for i, t in enumerate(out)]


def translate_all(sarvam: Sarvam, texts: list[str], language: str, source_language: str = "en") -> list[str]:
    """Translate short texts in one request, because Sarvam limits requests per minute. Line breaks do not survive
    translation, but numbered markers do. If any marker is lost, that group is translated one text at a time."""
    to = lambda t: sarvam.translate(t, f"{source_language}-IN", f"{language}-IN").strip()  # noqa: E731
    groups: list[list[str]] = [[]]
    for t in texts:
        if groups[-1] and sum(len(x) + 8 for x in groups[-1]) + len(t) > TRANSLATE_CHARS:
            groups.append([])
        groups[-1].append(t)

    def group(part: list[str]) -> list[str]:
        if len(part) > 1:
            found = MARKED.findall(to(" ".join(f"[[{i}]] {t}" for i, t in enumerate(part, 1))))
            if [n for n, _ in found] == [str(i) for i in range(1, len(part) + 1)] and all(t.strip() for _, t in found):
                return [t.strip() for _, t in found]
        return [to(t) for t in part]
    with ThreadPoolExecutor(3) as pool:
        return [t for part in pool.map(group, [g for g in groups if g]) for t in part]


def check_new(question: str, asked: list[str]) -> None:
    for q in asked:
        if SequenceMatcher(None, question.casefold(), q.casefold()).ratio() > 0.85:
            raise Rejected(f'"{q}" was already asked. Leave that idea out, and ask about another passage of the page.')


MENTIONS = re.compile(r"\b(according to|in|by|from) (the|these|your) (passages?|page|notes)\b|\bpassages? \d|\bthe (passages?|notes) (state|say|explain|mention)"
                      r"|\b(shown|seen|given|described|illustrated) (in|by|on) (the|this) (figure|diagram|graph|chart|table|image|caption)|\bfigure (caption|\d)"
                      r"|\b(in|from|by|of) (the|this|that) (worked |given |above )?example\b|\bworked example", re.IGNORECASE)


# Seen live at the end of a good point: "..., as stated in passage 1." The student sees no passage numbers.
TAIL = re.compile(r",?\s*(?:\((?:see |in |from )?|(?:as )?(?:stated |given |described |explained |shown )?(?:in|by|from|see) )"
                  r"passages? \d+(?:(?:, | and |, and )\d+)*\)?(?=\.?\s*$)", re.IGNORECASE)


def without_source(text: str) -> str:
    return TAIL.sub("", text)


def mentions_source(text: str) -> bool:
    return bool(MENTIONS.search(text))


def check_subject(text: str) -> None:
    if mentions_source(text):
        raise Rejected("Do not mention the passage, the page, a figure, an example or the notes. Ask about the subject itself.")


def check_numbers(numbers: list[int], cited: dict[int, Passage]) -> None:
    bad = [n for n in numbers if n not in cited]
    if bad:
        raise Rejected(f"These are not passage numbers: {bad}. Use the numbers in square brackets.")


def source(p: Passage) -> Source:
    return Source(page=p.page, quote=p.text, boxes=[p.bbox])


def supported(sarvam: Sarvam, claims: list[tuple[str, Passage]]) -> list[bool]:
    """A second model, Prism, checks each statement against the passage it cites."""
    if not claims:
        return []
    state = {"passages": {str(i): p.context for i, (_, p) in enumerate(claims)}}
    answers = sarvam.probability(state, {
        str(i): f"Does passage {i} state or directly imply every detail of this statement, with no name, number, place, "
                f"amount or fact changed? The statement may be in another language or wording. If the passage only asks about it or guesses, the answer is no. Statement: {text}" for i, (text, _) in enumerate(claims)})
    return [answers[str(i)] >= SUPPORTED for i in range(len(claims))]
