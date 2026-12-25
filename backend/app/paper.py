"""Mock paper: a timed exam from the notes. Section A is multiple choice, Section B is written or spoken answers.

The server keeps the clock, the answer key and the expected points until the paper is handed in."""

import logging
import random
import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field, replace
from typing import Literal, Self

from pydantic import BaseModel, Field, model_validator

from app.errors import AppError
from app.llm import Language, Rejected, check_new
from app.pdf import Page
from app.quiz import Mcq, write_mcq
from app.sarvam import Sarvam
from app.viva import Grade, MarkedPoint, Question, ask_page, feedback_words, grade_answer, usable_pages

Length = Literal["short", "full", "entrance"]
MCQ_SECONDS, WRITTEN_SECONDS = 60, 200  # short paper: 20 marks in 15 minutes; full paper: 40 marks in 30 minutes
GRACE = 15    # seconds for the last answers to arrive
ROUNDS = 2    # a second try fills gaps, and gives short notes more than one question a page
WEAK = 0.5
SAME = 0.89   # embeddings of live questions: the same question reworded scored 0.92 to 0.97, different ones 0.85 or less
clock = time.time


class Scheme(BaseModel):
    """How many questions a paper has, how long it takes and how it is marked. A student can set all of it."""
    mcqs: int = Field(default=5, ge=0, le=15)
    written: int = Field(default=3, ge=0, le=6)
    minutes: int | None = Field(default=None, ge=1, le=180)  # None: enough for the questions that were written
    mcq_marks: float = Field(default=1, gt=0, le=20)
    penalty: float = Field(default=0, ge=0, le=20)  # marks off for a wrong choice
    written_marks: float = Field(default=5, gt=0, le=20)

    @model_validator(mode="after")
    def makes_sense(self) -> Self:
        if not self.mcqs + self.written:
            raise ValueError("a paper needs a question")
        if self.penalty > self.mcq_marks:
            raise ValueError("a wrong answer cannot cost more than a right one earns")
        return self


SCHEMES: dict[Length, Scheme] = {
    "short": Scheme(), "full": Scheme(mcqs=10, written=6),
    "entrance": Scheme(mcqs=15, written=0, mcq_marks=4, penalty=1),  # as in NEET and JEE Main
}
log = logging.getLogger(__name__)


@dataclass
class Paper:
    language: Language
    mcqs: dict[str, Mcq]
    written: dict[str, Question]
    scheme: Scheme
    started: float | None = None
    result: dict | None = None
    lock: threading.Lock = field(default_factory=threading.Lock)

    @property
    def seconds(self) -> int:
        return self.scheme.minutes * 60 if self.scheme.minutes else len(self.mcqs) * MCQ_SECONDS + len(self.written) * WRITTEN_SECONDS

    @property
    def marks(self) -> float:
        return round(len(self.mcqs) * self.scheme.mcq_marks + len(self.written) * self.scheme.written_marks, 2)


def _fill[Q: (Mcq, Question)](count: int, order: list[Page], asked: list[str], write: Callable[[Page, list[str]], Q | None]) -> list[Q]:
    """Write `count` different questions, three pages at a time."""
    found: list[Q] = []
    turns = [order[i % len(order)] for i in range(count * ROUNDS)]
    while turns and len(found) < count:
        size = count - len(found)
        batch, turns = turns[:size], turns[size:]
        known = [*asked, *(q.written for q in found)]
        with ThreadPoolExecutor(3) as pool:
            replies = list(pool.map(lambda p: write(p, known), batch))  # noqa: B023 - used at once
        for q in replies:
            try:
                if q:
                    check_new(q.written, [f.written for f in found])  # questions written side by side can match
                    found.append(q)
            except Rejected:
                pass
    return found


def _different(sarvam: Sarvam, questions: list[Mcq | Question]) -> list[Mcq | Question]:
    """Leave out a question that asks the same as an earlier one in other words."""
    try:
        vectors = sarvam.embed([q.written for q in questions]) if questions else []
    except AppError as e:
        log.warning("repeated questions were not checked: %s", e.code)
        return questions
    kept: list[int] = []
    for i, v in enumerate(vectors):
        if all(sum(x * y for x, y in zip(v, vectors[k], strict=True)) < SAME for k in kept):
            kept.append(i)
    return [questions[i] for i in kept]


def write_paper(sarvam: Sarvam, pages: list[Page], language: Language, scheme: Scheme, used: list[int], asked: list[str],
                new_id: Callable[[], str], rng: random.Random | None = None) -> Paper:
    rng = rng or random.Random()
    a, b = scheme.mcqs, scheme.written
    order = usable_pages(pages, used, rng)
    later = order[a % len(order):] + order[:a % len(order)]  # Section B starts on pages that Section A did not use
    seeds = {p.number: rng.randrange(2**31) for p in order}
    mcqs: list[Mcq] = []
    written: list[Question] = []
    for _ in range(2):  # the second time only replaces questions that turned out to be the same
        known = [*asked, *(q.written for q in (*mcqs, *written))]
        done = [q.page for q in (*mcqs, *written)]
        with ThreadPoolExecutor(2) as pool:
            first = pool.submit(_fill, a - len(mcqs), sorted(order, key=lambda p: p.number in done), known,
                                lambda p, k: write_mcq(sarvam, p, language, k, seeds[p.number]))
            second = pool.submit(_fill, b - len(written), sorted(later, key=lambda p: p.number in done), known,
                                 lambda p, k: ask_page(sarvam, p, language, k))
            mcqs, written = mcqs + first.result(), written + second.result()
        new = _different(sarvam, [*written, *mcqs])
        # Very short notes can hold one idea. Then both sections ask about it, so neither is left empty.
        written, mcqs = [q for q in written if q in new] or written[:1], [q for q in mcqs if q in new] or mcqs[:1]
        if len(mcqs) == a and len(written) == b:
            break
    if (a and not mcqs) or (b and not written):
        raise AppError(502, "no_question", "A paper that matches your notes could not be written this time. Try again.")
    return Paper(language, {new_id(): q for q in mcqs}, {new_id(): q for q in written}, scheme)


def again(p: Paper) -> Paper:
    """The same questions with a fresh clock, once the first try is marked."""
    if p.result is None:
        raise AppError(409, "not_marked", "Hand in this paper before you sit it again.")
    return replace(p, started=None, result=None, lock=threading.Lock())


def cover(p: Paper) -> dict:
    return {"language": p.language, "mcqs": len(p.mcqs), "written": len(p.written), "marks": p.marks, "seconds": p.seconds,
            "mcq_marks": p.scheme.mcq_marks, "penalty": p.scheme.penalty, "written_marks": p.scheme.written_marks}


def start(p: Paper) -> dict:
    """The questions, without any answers. Starting twice does not reset the clock."""
    with p.lock:
        if p.started is None:
            p.started = clock()
    return {"seconds_left": max(0.0, p.started + p.seconds - clock()),
            "mcqs": [{"id": i, "question": q.question, "options": q.options} for i, q in p.mcqs.items()],
            "written": [{"id": i, "question": q.question} for i, q in p.written.items()]}


def _mark_written(sarvam: Sarvam, q: Question, text: str) -> Grade:
    if text:
        return grade_answer(sarvam, q, text)
    return Grade(page=q.page, score=0.0, feedback="", points=[MarkedPoint(**p.model_dump(), status="missed") for p in q.points])


def hand_in(sarvam: Sarvam, p: Paper, choices: dict[str, int], texts: dict[str, str]) -> dict:
    """Mark the paper once. If marking fails, nothing is stored, so the same answers can be sent again."""
    if p.started is None:
        raise AppError(409, "not_started", "Start this paper first.")
    now = clock()
    with p.lock:
        if p.result is None:
            p.result = _mark(sarvam, p, choices, {i: t.strip() for i, t in texts.items()}, now - p.started)
        return p.result


def _mark(sarvam: Sarvam, p: Paper, choices: dict[str, int], texts: dict[str, str], took: float) -> dict:
    if p.written and any(texts.get(i) for i in p.written):
        feedback_words(sarvam, p.language)  # translated once here, not once in every thread
    with ThreadPoolExecutor(3) as pool:
        grades = dict(zip(p.written, pool.map(lambda kv: _mark_written(sarvam, kv[1], texts.get(kv[0], "")), p.written.items()), strict=True))
    rows = []
    for i, q in p.mcqs.items():
        choice = choices.get(i)
        rows.append({"id": i, "kind": "mcq", "page": q.page, "topic": q.topic, "question": q.question,
                     "marks": p.scheme.mcq_marks if choice == q.answer else 0 if choice is None else -p.scheme.penalty, "out_of": p.scheme.mcq_marks, "answered": choice is not None,
                     "options": q.options, "choice": choice, "answer": q.answer, "explanation": q.explanation, "boxes": q.boxes})
    for i, q in p.written.items():
        g = grades[i]
        # Half marks at most. A question that could not be judged is left out of the total.
        rows.append({"id": i, "kind": "written", "page": q.page, "topic": q.topic, "question": q.question,
                     "marks": 0 if g.score is None else min(p.scheme.written_marks, int(g.score * p.scheme.written_marks * 2 + 0.5) / 2),
                     "out_of": 0 if g.score is None else p.scheme.written_marks, "answered": bool(texts.get(i)),
                     "text": texts.get(i, ""), "points": [m.model_dump() for m in g.points],
                     "boxes": [b for m in g.points for b in m.boxes]})
    weak = sorted((r for r in rows if r["out_of"] and r["marks"] / r["out_of"] < WEAK), key=lambda r: (r["marks"] / r["out_of"], -r["out_of"]))
    return {"language": p.language, "marks": round(sum(r["marks"] for r in rows), 2), "out_of": round(sum(r["out_of"] for r in rows), 2),
            "seconds_used": round(min(took, p.seconds)), "late": took > p.seconds + GRACE, "questions": rows,
            "weak": list({r["page"]: {"page": r["page"], "topic": r["topic"]} for r in reversed(weak)}.values())[::-1]}
